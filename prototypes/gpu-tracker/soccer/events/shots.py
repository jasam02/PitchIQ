"""Shots (every attempt at goal) and their outcomes, from the ball and the people at the full frame rate
(soccer/events/frames.py), the match state's goals, stoppages and restarts, and the restarts read from the ball itself
(soccer/events/restarts.py). Every candidate is kept with the measured evidence and the reason it was accepted or
rejected (the debug output). Rules: see RULES below (kept beside the code they describe).
"""
import math
import re

import numpy as np

from soccer import xg as xgm
from . import restarts as rs

# candidates
KICK_MS = 7.0               # the ball leaving a touch at this speed or more (fitted over frames.WIN_S)
RANGE_M = 35.0              # from this close to the centre of the goal it heads for
APPEAR_GAP_S = .2           # a ball first seen again after a gap this long or longer ...
APPEAR_MAX_S = 1.2          # ... and at most this long, already moving fast: a strike the camera did not see
TOWARD_DEG = 60.0           # heading within this angle of the goal mouth (wider than the aim: a ball in the air is
                            # placed where its projection meets the grass, off its real line)
# the kicker
KICKER_M = 3.5              # people collected around the strike (decide() applies the reach)
AIR_MS = 10.0               # the ball arrived this fast: in the air (a header, a volley) ...
KICK_AIR_M = 3.0            # ... and its striker may stand this far from where its projection meets the grass
KICKER_LOOK_S = (.3, .12)   # frames this long before / after the touch
HOLD_LOOK_S = .7            # who had the ball before the touch
HOLD_M = 1.5
# the flight and what came of it
FLIGHT_S = 3.0
KEEPER_LOOK_S = 2.5
KEEPER_M = 3.0              # a keeper's placed feet to the ball: a dive reaches this far
HOLD_SLOW_MS = 8.0          # 'a keeper had the ball': with it this slow before (at feet or in hands), not a cross passing
AREA_KEEPER_M = 1.8
LINE_M = 1.5
GOAL_S = 6.0
RESTART_LOOK_S = 60.0
RESTART_FAR_M = 45.0        # the ball seen moving farther than this from that goal line ...
MOVING_MS = 3.0
PLAY_ON_S = 1.0             # ... for this long in between: play went on (no restart)
END_ZONE_M = 12.0
CORNER_ZONE_M = 8.0
BLOCK_S = .7
BLOCK_TRAVEL_M = 16.0
BLOCK_NEAR_M = 2.0
TEAMMATE_KEEP_S = .6
RECV_FROM_S = .2
RECV_AWAY_M = 3.0
STEP_S = .4
DEDUP_S = .8
REPLAY_S = 120.0
REPLAY_M = 2.5
GOAL_HALF = 3.66
PREV_LINE_M = 3.0           # an unseen strike: the sighting before the gap this close to the traced line is where it was
STRIKE_MAX_MS = 40.0        # struck (nobody found along the line), when the ball covered the gap no faster than this
PEN_STATE_S = 5.0           # the match state's penalty (its law-14 layout) this close before a strike from a mark
SIX_DEPTH, SIX_HALF = 5.5, 9.16
BOX_DEPTH, BOX_HALF = 16.5, 20.16
STOPS = ('OUT_OF_PLAY', 'RESTART_PREPARATION', 'HALFTIME', 'HYDRATION_BREAK', 'NON_MATCH_FOOTAGE')
RESTART_TYPES = ('CORNER_KICK', 'GOAL_KICK', 'THROW_IN', 'FREE_KICK', 'PENALTY_KICK', 'KICK_OFF', 'UNKNOWN_RESTART')
_PLACE = re.compile(r'\((-?\d+(?:\.\d+)?), (-?\d+(?:\.\d+)?)\) m')


def _code(team):
    return {'A': 0, 'B': 1}.get(team, -9)


def _letter(code):
    return {0: 'A', 1: 'B'}.get(code)


class State:
    """The match state's timeline and events, indexed (fullmatch/gamestate.py)."""

    def __init__(self, state):
        state = state or {}
        tl = sorted(state.get('timeline') or [], key=lambda r: r['t0'])
        self.t0 = np.array([float(r['t0']) for r in tl])
        self.t1 = np.array([float(r['t1']) for r in tl])
        self.name = [r['state'] for r in tl]
        self.events = [e for e in (state.get('events') or []) if e.get('status') != 'removed']
        self.goals = sorted((float(e['t']), e.get('team')) for e in self.events if e.get('type') == 'GOAL')

    def at(self, t):
        k = int(np.searchsorted(self.t0, t, 'right'))-1
        if 0 <= k < len(self.name) and t < self.t1[k]:
            return self.name[k]
        return None

    def stopped(self, a, b, names=STOPS):
        """Whether a state in `names` overlaps [a, b]."""
        for k in range(max(0, int(np.searchsorted(self.t1, a))), len(self.name)):
            if self.t0[k] > b:
                break
            if self.name[k] in names and self.t1[k] > a:
                return True
        return False

    def restart_after(self, t, look):
        """The first restart event in (t, t+look]: (type, t, team, place or None) or None."""
        best = None
        for e in self.events:
            if e.get('type') not in RESTART_TYPES:
                continue
            te = float(e['t'])
            if t < te <= t+look and (best is None or te < best[1]):
                m = None
                for line in e.get('evidence') or []:
                    m = _PLACE.search(str(line))
                    if m:
                        break
                best = (e['type'], te, e.get('team'), (float(m.group(1)), float(m.group(2))) if m else None)
        return best


def aim(x0, y0, vx, vy, gx, W):
    """(metres outside the posts where the ball's line meets the goal line (0 between them), degrees between its
    direction and the nearest part of the goal mouth (0 when aimed between the posts)); (inf, 180) moving away."""
    if not (math.isfinite(vx) and math.isfinite(vy)) or (gx-x0)*vx <= 0:
        return math.inf, 180.0
    yc = y0+vy*(gx-x0)/vx
    miss = max(0.0, abs(yc-W/2)-GOAL_HALF)
    h = math.atan2(vy, vx)
    a1 = math.atan2(W/2-GOAL_HALF-y0, gx-x0)
    a2 = math.atan2(W/2+GOAL_HALF-y0, gx-x0)
    lo, hi = min(a1, a2), max(a1, a2)
    if lo <= h <= hi:
        return miss, 0.0
    circ = lambda a: min(abs(h-a), 2*math.pi-abs(h-a))   # noqa: E731
    return miss, math.degrees(min(circ(lo), circ(hi)))


def people_window(F, t0, t1):
    """{raw: (min distance, team, gk, hands seen)} of the people near the ball over the frames in [t0, t1]."""
    out = {}
    for k in range(F.frame(t0), min(F.n-1, F.frame(t1))+1):
        if F.t[k] > t1+1e-6:
            break
        for p in F.near(k):
            r = p['raw']
            cur = out.get(r)
            if cur is None or p['d'] < cur['d']:
                out[r] = dict(p, t=float(F.t[k]), hands=(p['hands'] or (cur['hands'] if cur else False)))
            elif p['hands']:
                cur['hands'] = True
    return out


def kicker(F, t0, att, path=None):
    """Who struck it: the people near the ball in the KICKER_LOOK_S around t0 (or along `path`, [(t, x, y)], the ball's
    line traced back over a stretch it was not seen). Returns ({'att': nearest attacker, 'def': nearest defender,
    'gk': nearest keeper, 'any': nearest}, the team that had the ball in the HOLD_LOOK_S before)."""
    near = {}
    if path is None:
        near = people_window(F, t0-KICKER_LOOK_S[0], t0+KICKER_LOOK_S[1])
    else:
        for tq, bx, by in path:
            k = F.frame(tq)
            x, y, team, gk, raw = F.players(k)
            if not len(x):
                continue
            d = np.hypot(x-bx, y-by)
            for j in np.flatnonzero(d <= KICKER_M):
                r = int(raw[j])
                if r not in near or d[j] < near[r]['d']:
                    near[r] = {'d': float(d[j]), 'team': int(team[j]), 'gk': bool(gk[j]), 'hands': False, 'raw': r,
                               'x': float(x[j]), 'y': float(y[j]), 't': float(F.t[k]), 'pid': int(F.raw_pid[r]) if r >= 0 else -1}
    best = {'att': None, 'def': None, 'gk': None, 'any': None}
    for p in near.values():
        if p['d'] > KICKER_M:
            continue
        if best['any'] is None or p['d'] < best['any']['d']:
            best['any'] = p
        if p['gk']:
            if best['gk'] is None or p['d'] < best['gk']['d']:
                best['gk'] = p
            continue
        key = 'att' if p['team'] == att else 'def' if p['team'] == 1-att else None
        if key and (best[key] is None or p['d'] < best[key]['d']):
            best[key] = p
    # who had it before: the team of the nearest person within HOLD_M on most frames of the HOLD_LOOK_S before
    votes = {}
    for k in range(F.frame(t0-HOLD_LOOK_S), F.frame(t0-.04)+1):
        ps = [p for p in F.near(k) if p['d'] <= HOLD_M]
        if ps:
            p = min(ps, key=lambda p: p['d'])
            team = 'gk' if p['gk'] else p['team']
            votes[team] = votes.get(team, 0)+1
    holder = max(votes, key=votes.get) if votes else None
    return best, holder


def flight(F, q0, touch_t, gx):
    """How the flight of the ball struck at oi-position q0 ended: {'reason': touch | goal_line | stop | lost | horizon,
    't', 'dt', 'x', 'y', 'travel', 'who': the nearest person there, 'hands': (dt, keeper) of a keeper's hands on it}."""
    o = F.oi
    t0 = float(F.t[o[q0]])
    nxt = touch_t[(touch_t > t0+.12) & (touch_t <= t0+FLIGHT_S)]
    t_touch = float(nxt[0]) if len(nxt) else None
    reason, last = 'horizon', q0
    q = q0+1
    while q < len(o) and F.t[o[q]] <= t0+FLIGHT_S:
        tq = float(F.t[o[q]])
        if tq-float(F.t[o[last]]) > .6:
            reason = 'lost'
            break
        xq = float(F.x[o[q]])
        if abs(xq-gx) <= 1.0 or (gx > 0 and xq > gx) or (gx == 0 and xq < 0):
            reason, last = 'goal_line', q
            break
        if t_touch is not None and tq >= t_touch-1e-6:
            reason, last = 'touch', q
            break
        if np.isfinite(F.sa[q]) and F.sa[q] < 2.0:
            reason, last = 'stop', q
            break
        last = q
        q += 1
    else:
        if reason == 'horizon' and (q >= len(o)):
            reason = 'lost'
    i_end = int(o[last])
    ex, ey = float(F.x[i_end]), float(F.y[i_end])
    who = keeper = None
    for k in range(max(0, i_end-3), min(F.n, i_end+4)):
        for p in F.near(k):
            if who is None or p['d'] < who['d']:
                who = p
            if p['gk'] and (keeper is None or p['d'] < keeper['d']):
                keeper = p
    hands = None
    for k in range(F.frame(t0), min(F.n-1, F.frame(t0+KEEPER_LOOK_S))+1):
        for p in F.near(k):
            if p['hands'] and p['gk'] and p['d'] <= KEEPER_M*2:
                hands = (float(F.t[k])-t0, p)
                break
        if hands:
            break
    return {'reason': reason, 't': float(F.t[i_end]), 'dt': float(F.t[i_end])-t0, 'x': ex, 'y': ey, 'q': int(last),
            'travel': float(math.hypot(ex-float(F.x[o[q0]]), ey-float(F.y[o[q0]]))), 'who': who, 'keeper': keeper, 'hands': hands}


def area_keeper(F, i, def_code, goal_x):
    """The player nearest the goal line inside the goal area grown by 1 m at frame i who is not of the attacking team
(the defending team's, or nobody's: a keeper the tracker did not name or gave no team), as {'x', 'y', 'raw', 'gk'},
or None."""
    x, y, team, gk, raw = F.players(i)
    if not len(x):
        return None
    sel = np.flatnonzero((team != 1-def_code) & (np.abs(x-goal_x) <= SIX_DEPTH+1.0) & (np.abs(y-F.W/2) <= SIX_HALF+1.0))
    if not len(sel):
        return None
    k = sel[np.argmin(np.abs(x[sel]-goal_x))]
    return {'x': float(x[k]), 'y': float(y[k]), 'raw': int(raw[k]), 'gk': bool(gk[k])}


def keeper_stop(F, fl, def_code, gx):
    """Whether the flight ended at the defending keeper: a keeper's hands on it, the defending keeper (or the defending
    player standing in the goal area, a keeper the tracker did not name) within KEEPER_M / AREA_KEEPER_M of the ball
    where the flight ended. Returns the reason or None."""
    if fl['hands'] is not None and fl['hands'][1]['team'] in (def_code, -9):
        return 'hands'
    if fl.get('keeper') is not None and fl['keeper']['team'] in (def_code, -9) and fl['keeper']['d'] <= KEEPER_M:
        return 'keeper'
    if abs(fl['x']-gx) <= BOX_DEPTH-4.0 and abs(fl['y']-F.W/2) <= SIX_HALF+3.0 and fl['reason'] in ('touch', 'stop', 'lost', 'goal_line'):
        i_end = F.frame(fl['t'])
        k = area_keeper(F, i_end, def_code, gx)
        if k is not None and math.hypot(k['x']-fl['x'], k['y']-fl['y']) <= AREA_KEEPER_M:
            return 'area_keeper'
    return None


def restart_after(F, S, still, t_end, gx, att):
    """What restarted play at that end after the flight: ('corner' | 'goal_kick', t, source) or None. The first restart
    within END_ZONE_M of that goal line in the RESTART_LOOK_S after the flight (a still ball that was then kicked
    (restarts.still_spells), or a restart of the match state with its place), a corner when within CORNER_ZONE_M of a
    touchline, else a goal kick (a placed ball's projection can be metres off: the goal area alone would miss many);
    None when play went on before it (the ball seen moving at MOVING_MS or more farther than RESTART_FAR_M from that goal
    line for PLAY_ON_S or more in between)."""
    cands = []
    for sp in still:
        if sp['t0'] <= t_end+.5:
            continue
        if sp['t0'] > t_end+RESTART_LOOK_S:
            break
        if sp.get('kind') == 'penalty':
            continue                  # a penalty mark: never a goal kick or a corner (and often the painted mark itself)
        if sp.get('kick_t') is not None:
            cands.append((sp['t0'], sp['x'], sp['y'], 'still'))
    for e in S.events:
        if e.get('type') not in RESTART_TYPES:
            continue
        te = float(e['t'])
        if not t_end+.5 < te <= t_end+RESTART_LOOK_S:
            continue
        m = None
        for line in e.get('evidence') or []:
            m = _PLACE.search(str(line))
            if m:
                break
        if m:
            cands.append((te, float(m.group(1)), float(m.group(2)), 'state'))
    cands.sort()
    found = None
    for t, x, y, src in cands:
        if abs(x-gx) <= END_ZONE_M:
            found = ('corner' if min(y, F.W-y) <= CORNER_ZONE_M else 'goal_kick', t, src)
            break
    if found is None:
        return None
    moving_far = 0.0
    o = F.oi
    for q in F.seen_between(t_end+.5, found[1]-.2):
        i = o[q]
        if abs(float(F.x[i])-gx) > RESTART_FAR_M and np.isfinite(F.sa[q]) and F.sa[q] >= MOVING_MS:
            moving_far += 1.0/F.fps
    if moving_far >= PLAY_ON_S:
        return None
    return found

def turn(vb, va):
    """Degrees between the ball's direction before and after a touch (None when either is unknown or under 2 m/s)."""
    if not (np.all(np.isfinite(vb)) and np.all(np.isfinite(va))):
        return None
    nb, na = float(np.hypot(*vb)), float(np.hypot(*va))
    if nb < 2.0 or na < 2.0:
        return None
    c = float(np.dot(vb, va))/(nb*na)
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def steps(F, q0, span=STEP_S):
    """(the largest, the median) single-step speed in m/s of the seen ball over the `span` after oi-position q0: a
    tracker jumping to another object (a head, a glove, a ball by the touchline) makes one step far longer than the
    rest; a ball in flight moves evenly."""
    o = F.oi
    t0 = float(F.t[o[q0]])
    out = []
    q = q0
    while q+1 < len(o) and F.t[o[q+1]] <= t0+span:
        a, b = o[q], o[q+1]
        dt = float(F.t[b]-F.t[a])
        if dt > 0:
            out.append(math.hypot(float(F.x[b]-F.x[a]), float(F.y[b]-F.y[a]))/dt)
        q += 1
    if not out:
        return None, None
    return max(out), float(np.median(out))


def receiver(F, t0, t_end, att, kicker_raw, x0, y0):
    """The attacking team's player (not the striker) who came nearest the ball in flight, between RECV_FROM_S after
    the strike and the end of the flight, away from the strike's place: (distance, seconds after the strike) or None.
    A team-mate meeting the ball is a pass (a through ball, a cross, a one-two), not an attempt at goal."""
    best = None
    for k in range(F.frame(t0+RECV_FROM_S), min(F.n-1, F.frame(t_end+.08))+1):
        bx, by = F.x[k], F.y[k]
        if not (np.isfinite(bx) and np.isfinite(by)) or math.hypot(bx-x0, by-y0) < RECV_AWAY_M:
            continue
        for p in F.near(k):
            if p['team'] != att or p['gk'] or p['raw'] == kicker_raw:
                continue
            if best is None or p['d'] < best[0]:
                best = (p['d'], float(F.t[k])-t0)
    return best


def block_near(F, t0, q0, def_code, gx):
    """A defending outfield player at the ball in the BLOCK_S after the strike, between the strike's place and the goal:
    (seconds after, distance, travel) or None."""
    o = F.oi
    x0, y0 = float(F.x[o[q0]]), float(F.y[o[q0]])
    best = None
    for k in range(F.frame(t0+.04), min(F.n-1, F.frame(t0+BLOCK_S))+1):
        bx, by = F.x[k], F.y[k]
        if not (np.isfinite(bx) and np.isfinite(by)):
            continue
        for p in F.near(k):
            if p['team'] != def_code or p['gk'] or p['d'] > BLOCK_NEAR_M:
                continue
            if abs(p['x']-gx) > abs(x0-gx)+1.0:      # behind the striker: not in the way
                continue
            if best is None or p['d'] < best[1]:
                best = (float(F.t[k])-t0, p['d'], float(math.hypot(bx-x0, by-y0)), p['raw'])
    return best


def _r(v, nd=2):
    return None if v is None or not isinstance(v, (int, float)) or not math.isfinite(float(v)) else round(float(v), nd)


def _who(F, p):
    if p is None:
        return None
    return {'d': _r(p['d']), 'team': p['team'], 'gk': bool(p['gk']), 'hands': bool(p.get('hands')),
            'raw': F.raw[p['raw']] if 0 <= p['raw'] < len(F.raw) else None, 'pid': p.get('pid')}


def after_line(F, S, fl, gx):
    """After a flight that reached the goal line: {'far': sightings AFTER_FAR_M or more from that line in
    AFTER_FROM_S..AFTER_TO_S after its end, 'stopped': the match state stopped play by then}; None for other flights."""
    if fl['reason'] != 'goal_line':
        return None
    t_end = float(fl['t'])
    k = F.oi[F.seen_between(t_end+AFTER_FROM_S, t_end+AFTER_TO_S)]
    far = int((np.abs(F.x[k]-gx) >= AFTER_FAR_M).sum()) if len(k) else 0
    return {'far': far, 'stopped': bool(S.stopped(t_end, t_end+AFTER_TO_S))}


def back_in_play(r):
    """Whether a flight that reached the goal line did not cross it (RULES, BACK IN PLAY)."""
    a = r.get('after')
    return (a is not None and r['flight']['reason'] == 'goal_line' and a['far'] >= AFTER_MIN_SEEN and not a['stopped']
            and r.get('restartOwn') is None)


def strike_place(F, q, vx, vy, who):
    """Where a ball first seen again after a gap (an 'appear' candidate at oi-position q, moving (vx, vy)) was struck:
    the traced line's point when the attacker found along it was there (kicker), else the sighting before the gap when it
    lies on that line (PREV_LINE_M) and the ball covered the gap no faster than STRIKE_MAX_MS. {'x', 'y', 't', 'how'}, or
    None (not known). Bosnia v Qatar 1:38:11: placed where it reappeared, 1.4 m out with xG .87, but struck ~14 m out."""
    o = F.oi
    t0, x0, y0 = float(F.t[o[q]]), float(F.x[o[q]]), float(F.y[o[q]])
    a = who.get('att')
    if a is not None and a.get('t') is not None and a['t'] < t0-1e-6:
        dt = a['t']-t0
        return {'x': x0+vx*dt, 'y': y0+vy*dt, 't': a['t'], 'how': 'line'}
    if a is not None:
        return None                   # the attacker struck it where it was seen: the place stands
    if q == 0:
        return {'x': None, 'y': None, 't': None, 'how': 'unknown'}
    tp, xp, yp = float(F.t[o[q-1]]), float(F.x[o[q-1]]), float(F.y[o[q-1]])
    lx, ly = x0+vx*(tp-t0), y0+vy*(tp-t0)
    fast = math.hypot(x0-xp, y0-yp)/max(t0-tp, 1e-6)
    if math.hypot(lx-xp, ly-yp) <= PREV_LINE_M and fast <= STRIKE_MAX_MS:
        return {'x': xp, 'y': yp, 't': tp, 'how': 'before'}
    return {'x': None, 'y': None, 't': None, 'how': 'unknown'}


def state_penalty(S, t0):
    """Whether the match state has a penalty taken just before t0 (a PENALTY_KICK, or a goal from a penalty)."""
    for e in S.events:
        te = float(e.get('t', -1e9))
        if e.get('type') == 'PENALTY_KICK' and t0-PEN_STATE_S <= te <= t0+1.0:
            return True
        if e.get('type') == 'GOAL' and t0-1.0 <= te <= t0+GOAL_S and any('a penalty at the' in str(x) for x in e.get('evidence') or []):
            return True
    return False


def scan(F, S, still=None):
    """Every candidate strike with its measured evidence (no decision): [{...}] in time order (see RULES)."""
    if still is None:
        still = rs.still_spells(F)
    o = F.oi
    if len(o) < 3:
        return []
    to = F.t[o]
    tq = F.touches()
    touch_t = to[tq] if len(tq) else np.zeros(0)
    cands = [(int(q), 'touch') for q in tq if np.isfinite(F.sa[q]) and F.sa[q] >= KICK_MS]
    gaps = np.r_[np.inf, np.diff(to)]
    for q in np.flatnonzero((gaps >= APPEAR_GAP_S) & (gaps <= APPEAR_MAX_S)):
        if np.isfinite(F.sa[q]) and F.sa[q] >= KICK_MS:
            cands.append((int(q), 'appear'))
    cands.sort()
    rows = []
    for q, kind in cands:
        i = int(o[q])
        t0 = float(F.t[i])
        vx, vy = (float(v) for v in F.va[q])
        if not (math.isfinite(vx) and math.isfinite(vy)) or abs(vx) < 1e-6:
            continue
        gx = F.L if vx > 0 else 0.0
        x0, y0 = float(F.x[i]), float(F.y[i])
        dist = math.hypot(gx-x0, F.W/2-y0)
        if dist > RANGE_M:
            continue
        miss, off = aim(x0, y0, vx, vy, gx, F.W)
        if off > TOWARD_DEG:
            continue
        att_l = F.attacker_of(gx, t0)
        if att_l is None:
            continue
        att = _code(att_l)
        path = None
        if kind == 'appear':
            t_prev = float(to[q-1]) if q > 0 else t0-APPEAR_MAX_S
            path = [(tp, x0+vx*(tp-t0), y0+vy*(tp-t0)) for tp in np.arange(t0, t_prev-1e-6, -.08)]
        who, holder = kicker(F, t0, att, path)
        fl = flight(F, q, touch_t, gx)
        def_code = 1-att
        rows.append({
            't': round(t0, 2), 'q': q, 'i': i, 'kind': kind, 'team': att_l, 'gx': gx, 'x': round(x0, 2), 'y': round(y0, 2),
            'speed': _r(F.sa[q], 1), 'before': _r(F.sb[q], 1), 'dist': round(dist, 1), 'miss': _r(miss, 1), 'off': round(off, 1),
            'state': S.at(t0), 'kicker': {k: _who(F, p) for k, p in who.items()}, 'holder': holder,
            'flight': {'reason': fl['reason'], 'dt': _r(fl['dt']), 'x': _r(fl['x'], 1), 'y': _r(fl['y'], 1), 'travel': _r(fl['travel'], 1),
                       't': _r(fl['t']), 'who': _who(F, fl['who']), 'hands': _r(fl['hands'][0]) if fl['hands'] else None},
            'keeper': keeper_stop(F, fl, def_code, gx),
            'block': (lambda b: None if b is None else {'dt': _r(b[0]), 'd': _r(b[1]), 'travel': _r(b[2], 1),
                                                         'raw': F.raw[b[3]] if 0 <= b[3] < len(F.raw) else None})(block_near(F, t0, q, def_code, gx)),
            'restart': (lambda r: None if r is None else {'kind': r[0], 't': _r(r[1]), 'source': r[2]})(restart_after(F, S, still, fl['t'], gx, att)),
            'steps': [_r(v, 1) for v in steps(F, q)],
            'turn': _r(turn(F.vb[q], F.va[q]), 0),
            'receiver': (lambda r: None if r is None else {'d': _r(r[0]), 'dt': _r(r[1])})(
                receiver(F, t0, fl['t'], att, (who['att'] or {}).get('raw', -9), x0, y0)),
            'goal': next((round(tg, 2) for tg, tm in S.goals if tm == att_l and 0 <= tg-t0 <= GOAL_S), None),
            'after': after_line(F, S, fl, gx),
            'stillBefore': next((round(sp['t1'], 2) for sp in still if 0 <= t0-sp['t1'] <= 1.5 and math.hypot(sp['x']-x0, sp['y']-y0) <= 3.0), None),
            'statePenalty': state_penalty(S, t0),
            'strike': strike_place(F, q, vx, vy, who) if kind == 'appear' else None,
        })

    return rows


# ---------------------------------------------------------------- the decision (RULES)
SHOT_MS = 15.0              # keeper evidence and a restart need the ball struck at least this fast (a through ball or
                            # a pass the keeper collects is slower; amateur cameras inflate speeds, never deflate them)
OFF_KEEP_DEG = 35.0
OFF_LINE_DEG = 25.0
OFF_LINE_OUT_DEG = 35.0     # ... when a corner or a goal kick at that end followed (a ball in the air: aim distorted)
MISS_LINE_M = 10.0
LINE_TRAVEL_M = 3.0
LOST_GOAL_M = 12.0          # a ball lost this close to the goal line on its way there may have gone out
RECV_M = 1.5                # a team-mate this close to the ball in flight met it: a pass
BLOCK_KEEP_S, BLOCK_KEEP_M = .5, 1.5
BLOCK_MISS_M, BLOCK_OFF_DEG, BLOCK_DIST_M = 6.0, 15.0, 25.0
HOLD_ATT_M = 1.0
KICK_TOUCH_M = 1.5          # an attacker this close at a seen touch struck it (KICKER_M along an unseen strike's line)
JUMP_RATIO = 3.5            # one step this many times the median step: the tracker jumped to another object
FLOW_MS, FLOW_DEG = 20.0, 25.0
POSSIBLE_MS = 15.0          # not confirmed: still listed as a possible shot (for the coach to check) when struck this
POSSIBLE_DIST_M = 25.0      # fast, from this close, aimed at the mouth (POSSIBLE_OFF_DEG), by an attacker
POSSIBLE_OFF_DEG = 15.0
LIKELY_CONF = .6
AFTER_FROM_S, AFTER_TO_S = .5, 2.5   # BACK IN PLAY: after a flight that reached the goal line, the ball seen in this window
AFTER_FAR_M = 20.0                   # this far from that line (beyond the penalty area) on AFTER_MIN_SEEN sightings or
AFTER_MIN_SEEN = 3                   # more, play not stopped and no corner or goal kick there given to the strike: the ball
                                     # never crossed it (a ball that did is behind the line or waiting for the restart)
FOLD_S = .6                 # an attempt nobody of the team was seen striking, this soon after the end of the team's previous
                            # attempt's flight at that goal: the same attempt going on (fold)
FOLD_ON_S = 2.5             # the ball seen again moving (an unseen strike) this soon after the end of the team's previous
                            # attempt's flight at the keeper or over the line between the posts: that attempt going on, whoever
                            # stood near its line (PSG v Bayern 05:12: the ball in the keeper's hands; 89:40: in the net, the
                            # goal given to it, the strike that went in called saved)
TIGHT_DEG = 6.0             # the goal mouth seen under this angle or less from where the ball was struck: as likely a cross
                            # along the goal line, a ball worked on the byline or a corner kick as a shot; possible at most
                            # (PSG v Bayern 05:10, 22:32, 31:36, 100:00, 0.8-5.9 degrees: none a shot on the video; the
                            # narrowest real attempt there 7.5)
RULES = """A candidate is a touch of the ball (frames.touches) after which it moves at KICK_MS or more, or the ball seen
again after APPEAR_GAP_S..APPEAR_MAX_S unseen already moving that fast (a strike the camera did not see), heading for a
goal (within TOWARD_DEG of its mouth) from within RANGE_M of its centre; the attacking team is the one attacking that
goal in the half.
NEVER A SHOT: the match state says the ball was out of play; a keeper had the ball before (their release); the
defending team had it in the HOLD_LOOK_S before at a seen touch with no attacker within HOLD_ATT_M (a back-pass, a
clearance); only a defender at the ball; the tracker jumped (a step JUMP_RATIO times the median); the ball arrived at
FLOW_MS or more and went on within FLOW_DEG (a flick or a ball in the air passing a head, not a new strike).
CONFIRMED by the outcome of the flight (each a piece of evidence):
  goal       the match state's goal for the team within GOAL_S: the team's last strike before it (a goal is always a
             shot: the guards above do not apply to it)
  keeper     struck at SHOT_MS or more within OFF_KEEP_DEG of the mouth, and the flight ended at the defending keeper:
             their hands on it, the keeper within KEEPER_M, or the player standing in the goal area (a keeper the
             tracker did not name)
  goal line  the ball reached the goal line, having travelled LINE_TRAVEL_M or more, within OFF_LINE_DEG of the mouth
             (OFF_LINE_OUT_DEG with a restart at that end after it) and its line within MISS_LINE_M of a post
  restart    struck at SHOT_MS or more, the flight reached the goal line or was lost on its way there within
             LOST_GOAL_M of it (went_out), and the next restart was a corner or a goal kick at that end (the ball went
             out over the goal line), the strike the last candidate before it
  block      struck at SHOT_MS or more from within BLOCK_DIST_M, aimed (within BLOCK_MISS_M of a post and BLOCK_OFF_DEG
             of the mouth), a defending outfield player within BLOCK_KEEP_M of the ball within BLOCK_KEEP_S
  none of these counts when a team-mate met the ball in flight (within RECV_M: a pass); with nobody of the attacking
  team seen at the ball, only the goal or the goal line count.
  BACK IN PLAY: a flight that reached the goal line counts as neither the goal line nor the ball going out when the ball
  was seen AFTER_FAR_M or more from that line on AFTER_MIN_SEEN sightings AFTER_FROM_S..AFTER_TO_S after, the match
  state did not stop play and no corner or goal kick at that end was given to the strike: a ball that crossed the line
  cannot be back in play that far that soon (amateur camera: a lofted clearance's ground point runs past the line, the
  projection of a ball in the air is always pushed away from the camera).
POSSIBLE (listed for the coach, not counted): no confirmation, but struck by an attacker at POSSIBLE_MS or more from
within POSSIBLE_DIST_M within POSSIBLE_OFF_DEG of the mouth, nobody of the team meeting it; and an attempt confirmed
from where the goal mouth was seen under TIGHT_DEG or less (a cross along the goal line, the corner kick itself), unless
it was the goal.
One attempt per strike: candidates of the same team within DEDUP_S are one; a new strike after the keeper's or a
defender's touch is a new attempt (a rebound). But an attempt nobody of the attacking team was seen striking that
starts within FOLD_S of the end of the team's previous attempt's flight at the same goal is that attempt going on (the
ball hidden behind a player and seen again moving): folded into it; when what stopped the first was not seen, the
continuation's outcome is the attempt's. So is the ball seen again moving (an unseen strike, whoever stood near its
line) within FOLD_ON_S of the end of a flight at the keeper or over the line between the posts: the ball in the keeper's
hands or in the net, the goal it was given going to the attempt."""


def _kicker_reach(r):
    """(attacker distance or None, defender distance or None) within the striker's reach (KICK_TOUCH_M at a seen touch,
    KICK_AIR_M for a ball that arrived in the air, 2.5 m along an unseen strike's line)."""
    k = r['kicker']
    reach = KICK_AIR_M if (r['before'] or 0) >= AIR_MS else KICK_TOUCH_M if r['kind'] == 'touch' else 2.5
    att_d = k['att']['d'] if k['att'] and k['att']['d'] <= reach else None
    def_d = k['def']['d'] if k['def'] and k['def']['d'] <= reach else None
    return att_d, def_d


def gate(r):
    """The reason a candidate can never be a shot (RULES: NEVER A SHOT), or None."""
    att = _code(r['team'])
    att_d, def_d = _kicker_reach(r)
    if r['state'] in ('OUT_OF_PLAY', 'HALFTIME', 'HYDRATION_BREAK', 'NON_MATCH_FOOTAGE'):
        return 'the ball was out of play'
    if r['holder'] == 'gk' and (r['before'] is None or r['before'] < HOLD_SLOW_MS):
        return 'a keeper had the ball'
    if r['kind'] == 'touch' and r['holder'] == 1-att and (att_d is None or att_d > HOLD_ATT_M):
        return 'the defending team had the ball'
    if att_d is None and r['holder'] != att and def_d is not None:
        return 'only a defender at the ball'
    smax, smed = r['steps']
    if smax is not None and smed and smax > JUMP_RATIO*smed:
        return 'the tracker jumped'
    if (r['before'] or 0) >= FLOW_MS and r['turn'] is not None and r['turn'] <= FLOW_DEG:
        return "the ball's flight went on (no new strike)"
    return None


def assign(rows):
    """Give each goal to the team's last candidate struck by an attacker before it (else its last candidate), and each
    restart to the last candidate before it at that end that passed the gate: 'goalOwn', 'restartOwn' (in place)."""
    for r in rows:
        r['restartOwn'] = None
        r['goalOwn'] = None
    groups = {}
    for r in rows:
        if r['goal'] is not None:
            groups.setdefault((r['team'], r['goal']), []).append(r)
    for (team, tg), rs_ in groups.items():
        struck = [r for r in rs_ if _kicker_reach(r)[0] is not None]
        last = max(struck or rs_, key=lambda r: r['t'])
        last['goalOwn'] = tg
    groups = {}
    for r in rows:
        if r['restart'] and r.get('gate') is None:
            groups.setdefault((r['gx'], r['restart']['t']), []).append(r)
    for rs_ in groups.values():
        last = max(rs_, key=lambda r: r['t'])
        last['restartOwn'] = last['restart']


def decide(r):
    """(evidence list or None, why, possible) of one candidate after gate() and assign() (RULES)."""
    if r['goalOwn'] is not None:
        return ['goal'], 'the match state has the goal', False
    if r.get('gate'):
        return None, r['gate'], False
    f = r['flight']
    att = _code(r['team'])
    att_d, def_d = _kicker_reach(r)
    unknown = att_d is None and r['holder'] != att
    recv = r['receiver']
    passed = recv is not None and recv['d'] <= RECV_M
    spd = r['speed'] or 0.0
    miss = r['miss'] if r['miss'] is not None else math.inf
    evs = []
    if r['keeper'] and r['off'] <= OFF_KEEP_DEG and not passed and spd >= SHOT_MS:
        evs.append('keeper')
    out_after = r['restartOwn'] is not None
    if (f['reason'] == 'goal_line' and (f['travel'] or 0) >= LINE_TRAVEL_M and miss <= MISS_LINE_M and not passed
            and r['off'] <= (OFF_LINE_OUT_DEG if out_after else OFF_LINE_DEG) and not back_in_play(r)):
        evs.append('goal_line')
    if out_after and r['off'] <= OFF_LINE_DEG and not passed and went_out(r) and spd >= SHOT_MS:
        evs.append('restart')
    b = r['block']
    if (b and b['dt'] <= BLOCK_KEEP_S and b['d'] <= BLOCK_KEEP_M and spd >= SHOT_MS and r['off'] <= BLOCK_OFF_DEG
            and miss <= BLOCK_MISS_M and r['dist'] <= BLOCK_DIST_M and not unknown):
        evs.append('block')
    if unknown:
        evs = [e for e in evs if e == 'goal_line']
    if evs:
        return evs, 'confirmed by ' + ', '.join(evs), False
    possible = (not unknown and not passed and spd >= POSSIBLE_MS and r['dist'] <= POSSIBLE_DIST_M
                and r['off'] <= POSSIBLE_OFF_DEG and miss <= MISS_LINE_M)
    why = 'nothing confirmed an attempt' + (' (a team-mate met the ball)' if passed else '')
    return None, why, possible


def went_out(r):
    """Whether the flight reached the goal line, or the ball was lost on its way there within LOST_GOAL_M of it: only
    then can the next restart at that end (a corner, a goal kick) be this shot's (a keeper who saved and held it also
    puts the ball down in the area)."""
    f = r['flight']
    if f['reason'] == 'goal_line':
        return not back_in_play(r)
    return f['reason'] in ('lost', 'horizon') and f['x'] is not None and abs(f['x']-r['gx']) <= LOST_GOAL_M


def outcome(r):
    """(outcome, why) of an accepted candidate: goal | saved | blocked | off_target | unclassified."""
    f = r['flight']
    if r['goalOwn'] is not None:
        return 'goal', 'the match state has the goal'
    def_code = 1-_code(r['team'])
    miss = r['miss'] if r['miss'] is not None else math.inf
    who = f['who']
    rs_ = r['restartOwn'] if went_out(r) else None
    b = r['block']
    # the restart says who touched it last (laws 16 and 17): a goal kick, the attacking team; a corner, the defending
    if rs_ is not None and rs_['kind'] == 'goal_kick':
        return 'off_target', 'it went out over the goal line (a goal kick followed): wide or over'
    if rs_ is not None and rs_['kind'] == 'corner':
        if r['keeper']:
            return 'saved', 'the keeper put it behind for a corner'
        if b and b['dt'] <= BLOCK_KEEP_S:
            return 'blocked', 'a defender deflected it behind for a corner'
        if miss <= 1.0:
            return 'saved', 'it was heading on target and went behind for a corner (tipped round or over)'
        return 'blocked', 'it went behind for a corner off a defender'
    if r['keeper']:
        return 'saved', {'hands': "the keeper's hands were on it", 'keeper': 'it ended at the keeper',
                         'area_keeper': 'it ended at the player in the goal area'}[r['keeper']]
    end_dx = abs(f['x']-r['gx']) if f['x'] is not None else math.inf
    if (who is not None and who['team'] == def_code and not who['gk'] and who['d'] is not None and who['d'] <= BLOCK_KEEP_M
            and f['reason'] in ('touch', 'stop') and end_dx > SIX_DEPTH):
        return 'blocked', 'an outfield defender stopped it'
    if f['reason'] == 'goal_line' and not back_in_play(r):
        if miss > .5:
            return 'off_target', f'it crossed the goal line {miss:.0f} m wide of the post' if miss >= 1 else 'it crossed the goal line just wide'
        return 'off_target', 'it reached the goal line between the posts without a goal or a keeper: over the bar or off the frame'
    if rs_ is not None and rs_['kind'] == 'goal_kick':
        return 'off_target', 'a goal kick followed (wide or over)'
    if b and b['dt'] <= BLOCK_KEEP_S and b['d'] <= 1.0:
        return 'blocked', 'a defender was at the ball just after the strike'
    return 'unclassified', 'what stopped it was not seen'


def confidence(r, evs):
    """0..1 from the evidence (see RULES; a ranking of how directly it was seen, not a probability)."""
    if 'goal' in evs:
        c = .95
    else:
        c = max({'keeper': .75 if r['keeper'] == 'hands' else .65, 'goal_line': .65, 'restart': .55, 'block': .5}[e] for e in evs)
        if len(evs) > 1:
            c = min(.9, c+.1*(len(evs)-1))
    if r['kind'] == 'appear':
        c -= .05
    if r['kicker']['att'] is None:
        c -= .1
    return round(max(.05, min(.99, c)), 2)


def dedupe(rows, key=lambda r: r['conf']):
    """One attempt per strike: rows of the same team within DEDUP_S are one, the best by `key` kept, taking a restart
    or a goal given to a row folded into it."""
    out = []
    for r in sorted(rows, key=lambda r: r['t']):
        if out and out[-1]['team'] == r['team'] and r['t']-out[-1]['t'] <= DEDUP_S:
            keep, drop = (r, out[-1]) if key(r) > key(out[-1]) else (out[-1], r)
            for f in ('restartOwn', 'goalOwn'):
                if keep.get(f) is None and drop.get(f) is not None:
                    keep[f] = drop[f]
            keep['merged'] = keep.get('merged', [])+[drop['t']]
            out[-1] = keep
            continue
        out.append(r)
    return out


def _unseen_strike(r):
    """Nobody of the attacking team was seen at the ball when it was struck (only the goal or the goal line count)."""
    return _kicker_reach(r)[0] is None and r['holder'] != _code(r['team'])


def _on_goal(r):
    """The attempt's flight ended at the keeper or crossed the goal line between the posts."""
    f = r['flight']
    return r.get('keeper') is not None or (f['reason'] == 'goal_line' and r.get('miss') is not None and r['miss'] <= 0
                                           and not back_in_play(r))


def fold(acc):
    """Fold each attempt nobody of the team was seen striking into the team's previous attempt at that goal when it
    starts within FOLD_S of the end of that attempt's flight, and the ball seen again moving within FOLD_ON_S of the end
    of a flight at the keeper or into the goal mouth (RULES): the earlier keeps the strike, takes a restart or a goal
    given to the later, and keeps it as 'continued' (outcome() reads it). The folded one leaves the list with its
    reason."""
    out = []
    for r in sorted(acc, key=lambda r: r['t']):
        prev = next((p for p in reversed(out) if p['team'] == r['team'] and p['gx'] == r['gx']), None)
        gap = r['t']-float(prev['flight']['t']) if prev is not None and prev['flight']['t'] is not None else None
        if gap is not None and ((r.get('goalOwn') is None and _unseen_strike(r) and 0 <= gap <= FOLD_S)
                                or (r['kind'] == 'appear' and _on_goal(prev) and 0 <= gap <= FOLD_ON_S)):
            for f in ('restartOwn', 'goalOwn'):
                if prev.get(f) is None and r.get(f) is not None:
                    prev[f] = r[f]
            prev['merged'] = prev.get('merged', [])+[r['t']]
            prev['continued'] = r
            r['decision'] = 'rejected'
            r['why'] = f"the attempt at {prev['t']:.2f} going on (nobody of the team seen striking it)"
            continue
        out.append(r)
    return out


def tight(acc, width):
    """(kept, possible): the accepted attempts, those struck from where the goal mouth was seen under TIGHT_DEG or less
    (not the goal) moved to possible (RULES)."""
    kept, out = [], []
    for r in acc:
        deg = math.degrees(xgm.geometry(r['x'], r['y'], r['gx'], width)[1])
        if r.get('goalOwn') is None and deg <= TIGHT_DEG:
            r['decision'], r['evidence'], r['conf'] = 'possible', [], .3
            r['why'] = (f"from where the goal mouth was seen under {deg:.0f} degrees: as likely a cross or a ball on the "
                        f"byline as a shot ({r['why']})")
            out.append(r)
        else:
            kept.append(r)
    return kept, out


def replays(acc):
    """Drop an attempt that repeats an earlier one of the same team (REPLAY_S or less before it, struck within REPLAY_M
    of the same place, its flight ending within 2 * REPLAY_M of the same place): a broadcast replay the match state did
    not mark as one. A rebound is struck from somewhere else. The dropped one keeps its row with the reason."""
    out = []
    for r in acc:
        twin = next((p for p in out if p['team'] == r['team'] and 0 < r['t']-p['t'] <= REPLAY_S
                     and math.hypot(r['x']-p['x'], r['y']-p['y']) <= REPLAY_M
                     and p['flight']['x'] is not None and r['flight']['x'] is not None
                     and math.hypot(r['flight']['x']-p['flight']['x'], r['flight']['y']-p['flight']['y']) <= 2*REPLAY_M), None)
        if twin is not None and r.get('goalOwn') is None:
            r['decision'] = 'rejected'
            r['why'] = f"a replay of the attempt at {twin['t']:.2f} (same place, same flight)"
            continue
        out.append(r)
    return out


def detect(F, S, still=None):
    """(shots, possible, debug rows): the accepted attempts (each with 'evidence', 'conf', 'outcome', 'outcomeWhy'),
    the possible ones (listed, not counted) and every candidate with its decision (see RULES)."""
    rows = scan(F, S, still)
    for r in rows:
        r['gate'] = gate(r)
    assign(rows)
    acc, pos = [], []
    for r in rows:
        evs, why, possible = decide(r)
        r['decision'] = 'shot' if evs else ('possible' if possible else 'rejected')
        r['why'] = why
        if evs:
            r['evidence'] = evs
            r['conf'] = confidence(r, evs)
            acc.append(r)
        elif possible:
            r['evidence'] = []
            r['conf'] = .3
            pos.append(r)
    acc, narrow = tight(replays(fold(dedupe(acc))), F.W)
    pos += narrow
    taken = [r['t'] for r in acc]
    pos = [r for r in dedupe(pos) if not any(abs(r['t']-t) <= DEDUP_S for t in taken)]
    for r in acc+pos:
        r['outcome'], r['outcomeWhy'] = outcome(r)
        c = r.pop('continued', None)
        if c is not None and r['outcome'] == 'unclassified':
            o, why = outcome(c)
            if o != 'unclassified':
                r['outcome'], r['outcomeWhy'] = o, f'{why} (seen again at {c["t"]:.2f}, going on)'
    return acc, pos, rows
