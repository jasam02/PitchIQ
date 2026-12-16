"""Attacking play over a whole match, read from the saved ball and player positions (nothing is detected again): SHOTS
with their outcome, CORNERS with what came of them, and ENTRIES into the final third and the penalty area by channel.
The match-level builder and its cache are fullmatch/attacking.py; this module only computes.

Inputs. T: the raw frame table of possession v2 (fullmatch/possession_match.frame_table: the ball at the full frame
rate, 'bst' 1 where it was tracked, its pitch place bx / by in metres, and the people near it per frame with their team
code, nr_team: 0 A, 1 B, -1 no team, -2 role unknown, -3 a goalkeeper without a team, and nr_hands where a goalkeeper's
hands were on it). data: the match's MatchData (5 Hz; soccer/moments/data.py) prepared as the key-moments report
prepares it (people, halftime, open play, state). engine: the key-moments engine over it (soccer/moments/engine.py: each
team's direction) with its action layer (soccer/moments/actions.py: control spells, the ball at players' feet). state:
the match state (fullmatch/gamestate.py: timeline and events).

Pitch coordinates are metres, x along the length (0 at the left goal line), y across (0 the far touchline, width the
camera's side). A team's depth is metres from its own goal line along its attack; lateral is metres to its LEFT as it
faces the goal it attacks (context.TeamContext), so 'left' and 'right' channels are the attacking team's own.

SHOTS. A strike is the tracked ball leaving a place within GOAL_M of a goal's centre at STRIKE_MS..MAX_MS (a straight
line fitted over FWD_S), at least RISE_MS faster than over the BACK_S before, within ANGLE_DEG of the line to that
goal's centre; strikes within DEDUP_S of the previous one are one strike; the attacking team is the one attacking that
goal in the period. What came next decides whether it was a shot, because a strike alone is most often something else
on single-camera footage (a back-pass, a cross, a clearance, a goal kick, the tracker jumping between feet):
  - FAST: the ball was next seen in the goal's area (within AREA_M of the goal line, within CORRIDOR_M of its centre
    across) within ARRIVE_S;
  - HELD: within HOLD_LOOK_S a goalkeeper of the defending team had it in their hands near that goal, or someone
    standing in that goal area had it at their feet for HOLD_S or more; or the match state has a goal for the team.
  Never a shot: the other team had the ball until BACKPASS_S or more before the strike (it released it: a back-pass,
  a clearance); the path after the strike is not a line (rms over .5 s above PATH_RMS_M: the tracker jumped); the
  state says the ball was out of play; the goal mouth looks narrower than MOUTH_DEG from the ball (on the goal line
  beside the goal: a ball rolled along the line, a keeper walking with it).
  LIKELY shot: FAST and HELD, an attacker within NEAR_M of the ball in the NEAR_LOOK_S before the strike (someone
  struck it: without one it was a keeper's kick or the tracker jumping), and not led by a defender (the person nearest
  the ball, within DEF_LED_M, is the defending team's with no attacker as near). POSSIBLE shot: FAST or HELD otherwise:
  listed for the coach to check, counted only when the coach says it was a shot (fullmatch/attacking.py keeps the
  checks). A GOAL of the match state is always a shot: its strike is the scoring team's last strike towards that goal
  from GOAL_STRIKE_S before it (else none is placed); the team's strikes in the GOAL_LOOK_S before a goal are its move.
  Measured against by-eye verdicts of every candidate of the amateur Veo match (138) and of 70 of the broadcast's 133
  (the same verdicts set these rules: not a held-out test). Amateur: 4 goals (3 strikes placed right, 1 not placed),
  1 likely shot (a shot), 31 possible (8 shots, 19 not, 4 unclear); 3 real shots not listed. Broadcast: 3 goals (2
  placed right, 1 at the cut-back before it), 10 likely (5 shots, 1 unclear, 4 not reviewed), 48 possible (6 shots,
  16 not, 1 unclear, 25 not reviewed); 2 reviewed shots not listed.
  Outcomes: goal (the state's), saved (HELD), off target (the ball crossed the goal line beside the goal, or a goal
  kick followed within RESTART_S), blocked (a defender within BLOCK_M touched it first, away from the goal area), else
  unclear. Set piece: a free kick or a penalty of the team's in the RESTART_S before the strike.

CORNERS. Possible corner kicks: the tracked ball still (under CORNER_STILL_MS for CORNER_STILL_S) within CORNER_NEAR_M
of a corner point and then kicked (CORNER_KICK_MS within CORNER_KICK_S); a corner layout (someone within CORNER_LAYOUT_M
of a corner point with CORNER_CROWD or more in that penalty area); the state's CORNER_KICK events; one per
CORNER_DEDUP_S. A corner is kept with the state's event, or with both the ball and the layout (either alone was most
often something else: a throw-in by the flag, a ball boy's ball, players walking). The team is the one attacking that
end in the period; side is the attacking team's left or right. Outcome: goal (the state's, within CORNER_GOAL_S), shot
(a counted shot within CORNER_FOLLOW_S), short (a team-mate near the corner had the ball first), kept (the team had
it in the penalty area within CORNER_KEPT_S), cleared (the other team had it next within CORNER_CLEARED_S), else
unclear. By eye on all 27 candidates of both matches: amateur 3 of the 5 kept were corners (1 corner of the 4 seen
dropped), broadcast 8 of 9 (2 more unclear; 1 of 9 dropped); the team right on all 11.

ENTRIES. A team ENTERS its attacking final third (depth >= 2/3 of the length) or the penalty area it attacks when the
tracked live ball, seen outside the zone, is next seen inside it at most ENTRY_GAP_S later with no dead ball between,
and the ball had not been inside the zone in the ENTRY_OUT_S before (a ball on the line is one entry, not many). The
entry is the team's when the last control spell before it (within ENTRY_LOOK_S) was that team's, or, with no spell
before, when the first one after it was; an entry after the other team's touch (a back-pass to their own keeper, a
clearance, a deflection) or with nobody seen on the ball is not counted. Its channel is where the ball crossed into the
zone: left, centre or right third of the width as the team attacks. A penalty-area entry also needs the ball at least
ENTRY_DEEP_M inside the area within ENTRY_DEEP_S (a ball rolled along the line is not one). 'Kept': a control spell of
the team inside the zone within ENTRY_KEEP_S. Measured by eye on samples of entries: broadcast 17 of 19 real (the
others a midfield scramble, a tracker jump), kept right on 14 of 16; amateur Veo 18 of 27 (the others mostly a ball
on the box line or a restart, and 3 the other team's ball), kept right on 12 of 16. Counts are of the entries SEEN: the
ball is not tracked all the time (on single-camera amateur footage about two thirds of in-play time), so the real
number is higher; the share of in-play time the ball was tracked is reported beside them.
"""
import math

import numpy as np

VERSION = '2'
BOX_DEPTH, BOX_HALF = 16.5, 20.16        # the penalty area (law 1): 16.5 m deep, 40.32 m wide
SIX_DEPTH, SIX_HALF = 5.5, 9.16          # the goal area
GOAL_HALF = 3.66                          # half the goal's width
TEAMS = ('A', 'B')
# shots
FWD_S, BACK_S = .3, .3
STRIKE_MS, RISE_MS, MAX_MS = 9.0, 4.0, 40.0
GOAL_M = 32.0
ANGLE_DEG = 40.0
MOUTH_DEG = 4.0
DEDUP_S = 1.5
FOLLOW_S = 3.0
AREA_M = 6.0
CORRIDOR_M = 14.0
CTRL_M = 1.3
SLOW_MS = 5.0
BLOCK_M = 1.8
ARRIVE_S = .8
HOLD_LOOK_S = 3.0
HOLD_S = .4
HOLD_NEAR_M = 1.5
HANDS_M = 18.5
GOAL_EVENT_S = 6.0
BACKPASS_S = .3
CTL_LOOK_S = 1.0
NEAR_LOOK_S = .6
NEAR_M = 2.0
DEF_LED_M = 1.5
PATH_RMS_M = 4.0
GOAL_LOOK_S = 10.0
GOAL_STRIKE_S = 3.0
RESTART_S = 15.0
SET_PIECE_S = 10.0
CLIP_BEFORE_S, CLIP_AFTER_S = 6.0, 4.0
# corners
CORNER_NEAR_M = 6.0
CORNER_STILL_MS = 1.5
CORNER_STILL_S = .5
CORNER_KICK_MS = 8.0
CORNER_KICK_S = 25.0
CORNER_LAYOUT_M = 2.5
CORNER_CROWD = 5
CORNER_DEDUP_S = 25.0
CORNER_LAYOUT_GAP_S = .5      # layout moments this close are one burst (the raw candidates)
CORNER_FOLLOW_S = 10.0
CORNER_GOAL_S = 12.0
CORNER_SHORT_M = 12.0
CORNER_KEPT_S = 6.0
CORNER_CLEARED_S = 8.0
CORNER_CLIP_BEFORE_S, CORNER_CLIP_AFTER_S = 5.0, 10.0   # the kick is seen up to 6 s after the candidate's moment
# entries
ENTRY_GAP_S = 2.0
ENTRY_OUT_S = 2.0
ENTRY_LOOK_S = 3.0
ENTRY_KEEP_S = 4.0
ENTRY_DEEP_M, ENTRY_DEEP_S = 1.0, 3.0     # a box entry: the ball this far inside the area within this long


def _f(v, nd=2):
    return None if v is None or not math.isfinite(float(v)) else round(float(v), nd)


def channel(lat, width):
    """The attacking team's channel of a lateral position (metres to its left of the long axis)."""
    return 'left' if lat > width/6 else 'right' if lat < -width/6 else 'centre'


def tracked_share(data, actions):
    """Share of live (open-play) samples whose ball is tracked on the pitch."""
    live = actions.live
    n = int(np.sum(live))
    return round(float(np.sum(actions.tracked))/n, 3) if n else None


def _window(t, key=None):
    k = float(t if key is None else key)
    return {'t0': round(max(0.0, k-CLIP_BEFORE_S), 2), 't1': round(k+CLIP_AFTER_S, 2), 'key': round(k, 2)}


def _label(data, pid):
    if pid is None or not (0 <= int(pid) < len(data.people)):
        return None
    p = data.people[int(pid)]
    label = p.get('display') or ''
    return {'id': p.get('id'), 'label': label} if label else {'id': p.get('id'), 'label': None}


# ---------------------------------------------------------------- the ball's velocity, vectorised
def _slopes(tt, vv, lo, hi):
    """Least-squares slope of vv over tt[lo:hi] for every window (arrays of start / end indices); nan where fewer than 3
    samples or a time span under .1 s (shots1.vel)."""
    n = (hi-lo).astype(float)
    c = lambda a: np.r_[0.0, np.cumsum(a)]   # noqa: E731
    St, Sv, Stt, Stv = c(tt), c(vv), c(tt*tt), c(tt*vv)
    st, sv = St[hi]-St[lo], Sv[hi]-Sv[lo]
    stt, stv = Stt[hi]-Stt[lo], Stv[hi]-Stv[lo]
    den = n*stt-st*st
    out = np.full(len(lo), np.nan)
    ok = n >= 3
    span = np.zeros(len(lo))
    span[ok] = tt[hi[ok]-1]-tt[lo[ok]]
    ok &= span >= .1
    ok &= den > 0
    out[ok] = (n[ok]*stv[ok]-st[ok]*sv[ok])/den[ok]
    return out


class _Ball:
    """The tracked ball of the frame table and the people near it."""

    def __init__(self, T):
        self.T = T
        self.t, self.x, self.y = np.asarray(T['t'], float), np.asarray(T['bx'], float), np.asarray(T['by'], float)
        self.obs = np.flatnonzero((np.asarray(T['bst']) == 1) & np.isfinite(self.x))
        self.L, self.W = float(T['length']), float(T['width'])
        self.fps = float(T['fps'])

    def near(self, i):
        T = self.T
        a, b = int(T['nr_start'][i]), int(T['nr_start'][i+1])
        return [(float(T['nr_dp'][k]), int(T['nr_team'][k]), bool(T['nr_hands'][k]), float(T['nr_x'][k]), float(T['nr_y'][k]))
                for k in range(a, b) if np.isfinite(T['nr_dp'][k])]

    def vel(self, lo, hi):
        """(vx, vy, n) fitted over the observed samples in [lo, hi] (shots1.vel), or None."""
        o = self.obs
        sel = o[(self.t[o] >= lo) & (self.t[o] <= hi)]
        if len(sel) < 3:
            return None
        tt = self.t[sel]-self.t[sel].mean()
        if np.ptp(tt) < .1:
            return None
        return np.polyfit(tt, self.x[sel], 1)[0], np.polyfit(tt, self.y[sel], 1)[0], len(sel)


def strikes(ball, data):
    """Every strike towards a goal (see the module doc): [{i, t, x, y, speed, before, dist, angle, gx, team}]."""
    o = ball.obs
    if len(o) < 3:
        return []
    to, xo, yo = ball.t[o], ball.x[o], ball.y[o]
    base = to[0]
    tt = to-base
    f_lo = np.searchsorted(to, to, 'left')
    f_hi = np.searchsorted(to, to+FWD_S, 'right')
    b_lo = np.searchsorted(to, to-BACK_S, 'left')
    b_hi = np.searchsorted(to, to, 'right')
    fvx, fvy = _slopes(tt, xo, f_lo, f_hi), _slopes(tt, yo, f_lo, f_hi)
    bvx, bvy = _slopes(tt, xo, b_lo, b_hi), _slopes(tt, yo, b_lo, b_hi)
    sf = np.hypot(fvx, fvy)
    sb = np.where(np.isfinite(bvx), np.hypot(bvx, bvy), 0.0)
    cand = np.flatnonzero(np.isfinite(sf) & (sf >= STRIKE_MS-1e-6) & (sf <= MAX_MS+1e-6) & (sf-sb >= RISE_MS-1e-6))
    L, W = ball.L, ball.W
    raw = []
    for q in cand:
        i = int(o[q])
        # exact values as the reference (np.polyfit over the window) where the vectorised filter let a sample through
        f = ball.vel(ball.t[i], ball.t[i]+FWD_S)
        if f is None:
            continue
        b = ball.vel(ball.t[i]-BACK_S, ball.t[i])
        v_f = float(np.hypot(f[0], f[1]))
        v_b = float(np.hypot(b[0], b[1])) if b else 0.0
        if not (STRIKE_MS <= v_f <= MAX_MS and v_f-v_b >= RISE_MS):
            continue
        gx = L if f[0] > 0 else 0.0
        dist = float(np.hypot(gx-ball.x[i], W/2-ball.y[i]))
        if dist > GOAL_M:
            continue
        tg = np.array([gx-ball.x[i], W/2-ball.y[i]])
        ang = float(np.degrees(np.arccos(np.clip(np.dot(tg, [f[0], f[1]])/(np.linalg.norm(tg)*v_f), -1, 1))))
        if ang > ANGLE_DEG:
            continue
        raw.append((i, v_f, v_b, gx, dist, ang))
    out = []
    for i, v_f, v_b, gx, dist, ang in raw:
        # how wide the goal mouth looks from the ball: next to nothing on the goal line beside the goal
        dx, dy = max(abs(gx-float(ball.x[i])), .05), abs(float(ball.y[i])-W/2)
        mouth = math.degrees(math.atan2(dy+GOAL_HALF, dx)-math.atan2(dy-GOAL_HALF, dx))
        if out and ball.t[i]-out[-1]['t'] <= DEDUP_S:
            continue
        s = data.sample_at(float(ball.t[i]))
        per = data.periods[int(data.period[s])] if 0 <= int(data.period[s]) < len(data.periods) else {}
        a = per.get('attacksRight')
        team = (a if gx == L else ('B' if a == 'A' else 'A')) if a in ('A', 'B') else None
        out.append({'i': i, 't': float(ball.t[i]), 'x': float(ball.x[i]), 'y': float(ball.y[i]), 'speed': v_f, 'before': v_b,
                    'dist': dist, 'angle': ang, 'mouth': mouth, 'gx': gx, 'team': team, 's': s})
    return out


def _follow(ball, i0, gx, team):
    """Where the ball went after the strike at frame i0 (shots1.follow): (outcome, seconds after)."""
    t, x, y, L, W = ball.t, ball.x, ball.y, ball.L, ball.W
    att = {'A': 0, 'B': 1}.get(team, -9)
    dfn = 1-att if att in (0, 1) else -9
    end = np.searchsorted(t, t[i0]+FOLLOW_S)
    o = ball.obs
    seen = o[(o > i0) & (o < end)]
    sx, sy = x[i0], y[i0]
    for k in seen:
        dline = abs(gx-x[k])
        past = (x[k] > L) if gx == L else (x[k] < 0)
        if (dline <= AREA_M or past) and abs(y[k]-W/2) <= CORRIDOR_M:
            return 'reached_goal_area', float(t[k]-t[i0])
        if past:
            return 'past_goal_line_wide', float(t[k]-t[i0])
        nb = ball.near(k)
        v = ball.vel(t[k]-.15, t[k]+.15)
        sp = float(np.hypot(v[0], v[1])) if v else 99.0
        moved = float(np.hypot(x[k]-sx, y[k]-sy))
        for dp, tm, hands, _, _ in nb:
            if hands and tm == dfn:
                return 'keeper_hands', float(t[k]-t[i0])
        if moved > 4:
            if any(tm == att and dp <= CTRL_M for dp, tm, _, _, _ in nb) and sp <= SLOW_MS:
                return 'teammate_control', float(t[k]-t[i0])
            if any(tm in (dfn, -3) and dp <= BLOCK_M for dp, tm, _, _, _ in nb):
                return 'defender_touch', float(t[k]-t[i0])
    return 'lost', float(t[seen[-1]]-t[i0]) if len(seen) else 0.0


def _features(ball, data, engine, c, state_at, events):
    """The evidence around one strike (the names of the scratch measurement: features1-3, the goal-area hold)."""
    t, x, y, L, W, T = ball.t, ball.x, ball.y, ball.L, ball.W, ball.T
    i, gx, team = c['i'], c['gx'], c['team']
    att = {'A': 0, 'B': 1}.get(team, -9)
    dfn = 1-att if att in (0, 1) else -9
    f = {}
    # the people around the ball in the .6 s before the strike
    lo = int(np.searchsorted(t, c['t']-NEAR_LOOK_S))
    best_att, best_def = math.inf, math.inf
    for k in range(lo, i+1):
        for dp, tm, _, _, _ in ball.near(k):
            if tm == att:
                best_att = min(best_att, dp)
            elif tm == dfn or tm == -3:
                best_def = min(best_def, dp)
    f['attNear'] = best_att if best_att <= NEAR_M else None
    f['defNear'] = best_def if best_def <= NEAR_M else None
    f['outcome'], f['outT'] = _follow(ball, i, gx, team)
    # a goalkeeper's hands within HOLD_LOOK_S near the target goal
    end3 = int(np.searchsorted(t, c['t']+HOLD_LOOK_S))
    hands = None
    for k in range(i, end3):
        for dp, tm, h, nx, _ in ball.near(k):
            if h and np.isfinite(nx) and abs(nx-gx) <= HANDS_M and tm in (dfn, -3):
                hands = float(t[k]-c['t'])
                break
        if hands is not None:
            break
    f['keeperHands'] = hands
    # the ball at the feet of someone standing in the goal area of the target goal
    hold = 0
    for k in range(i+3, end3):
        if not (T['bst'][k] == 1 and np.isfinite(x[k])):
            continue
        best = None
        for dp, tm, _, nx, ny in ball.near(k):
            if np.isfinite(nx) and (best is None or dp < best[0]):
                best = (dp, nx, ny)
        if best and best[0] <= HOLD_NEAR_M and abs(gx-best[1]) <= SIX_DEPTH and abs(best[2]-W/2) <= SIX_HALF:
            hold += 1
    f['goalAreaHold'] = hold/ball.fps
    f['isGoal'] = any(e['type'] == 'GOAL' and 0 <= float(e['t'])-c['t'] <= GOAL_EVENT_S for e in events)
    # the path after the strike: a line, or the tracker jumping
    o = ball.obs
    sel = o[(t[o] >= c['t']) & (t[o] <= c['t']+.5)]
    if len(sel) >= 4:
        tt = t[sel]-t[sel].mean()
        res = []
        for v in (x[sel], y[sel]):
            co = np.polyfit(tt, v, 1)
            res.append(v-np.polyval(co, tt))
        f['pathRms'] = float(np.sqrt(np.mean(res[0]**2+res[1]**2)))
    else:
        f['pathRms'] = None
    # the control spells around it
    A = engine.actions
    before = [s for s in A.controls if s.t1 <= c['t']+.3 and c['t']-s.t1 <= CTL_LOOK_S]
    b = before[-1] if before else None
    f['ctlTeam'] = b.team if b else None
    f['ctlBefore'] = c['t']-b.t1 if b else None
    f['ctlPid'] = b.pid if b else None
    f['state'] = state_at(c['t'])
    return f


def _state_lookup(timeline):
    t0 = np.array([float(iv['t0']) for iv in timeline]) if timeline else np.zeros(0)
    names = [iv.get('state') for iv in timeline]

    def at(t):
        k = int(np.searchsorted(t0, t, 'right'))-1
        if k < 0 or k >= len(names):
            return None
        return names[k] if float(timeline[k]['t1']) > t else None
    return at


def classify(c, f):
    """('likely' | 'possible' | None, fast, held) of a strike and its evidence (see the module doc)."""
    if c['team'] not in TEAMS:
        return None, False, False
    fast = f['outcome'] == 'reached_goal_area' and f['outT'] <= ARRIVE_S
    held = bool(f['isGoal']) or f['keeperHands'] is not None or f['goalAreaHold'] >= HOLD_S-1e-9
    if f['ctlTeam'] and f['ctlTeam'] != c['team'] and (f['ctlBefore'] or 0) >= BACKPASS_S:
        return None, fast, held
    if f['pathRms'] is not None and f['pathRms'] > PATH_RMS_M:
        return None, fast, held
    if f['state'] in ('OUT_OF_PLAY', 'HYDRATION_BREAK'):
        return None, fast, held
    if c.get('mouth') is not None and c['mouth'] < MOUTH_DEG:
        return None, fast, held
    if not (fast or held):
        return None, fast, held
    led = f['defNear'] is not None and f['defNear'] <= DEF_LED_M and (f['attNear'] is None or f['attNear'] > f['defNear'])
    shooter = f['attNear'] is not None
    return ('likely' if fast and held and shooter and not led else 'possible'), fast, held


def _outcome(f, restart):
    if f['isGoal']:
        return 'goal'
    if f['keeperHands'] is not None or f['goalAreaHold'] >= HOLD_S-1e-9:
        return 'saved'
    if f['outcome'] == 'past_goal_line_wide' or restart == 'GOAL_KICK':
        return 'off_target'
    if f['outcome'] == 'defender_touch':
        return 'blocked'
    return 'unclear'


def _evidence(fast, held, f, outcome):
    parts = []
    if fast:
        parts.append(f"the ball reached the goal area {f['outT']:.1f} s after the strike")
    if f['keeperHands'] is not None:
        parts.append(f"the keeper had it in their hands {f['keeperHands']:.1f} s later")
    elif f['goalAreaHold'] >= HOLD_S-1e-9:
        parts.append('a player standing in the goal area then had it')
    if outcome == 'off_target':
        parts.append('it went past the goal line beside the goal' if f['outcome'] == 'past_goal_line_wide' else 'a goal kick followed')
    text = '; '.join(parts)
    return (text[:1].upper()+text[1:]+'.') if text else ''


def _shot(data, engine, c, f, tier, outcome, events, evidence):
    ctx = engine.ctx.get(c['team']) if c['team'] in TEAMS else None
    s = c['s']
    L = float(data.length)
    if ctx is not None and ctx.dir[s] != 0:
        depth, lat = float(ctx.depth(c['x'], s)), float(ctx.lateral(c['y'], s))
    else:
        depth = L-abs(c['gx']-c['x'])
        lat = None
    in_box = abs(c['gx']-c['x']) <= BOX_DEPTH and abs(c['y']-float(data.width)/2) <= BOX_HALF
    set_piece = None
    for e in events:
        if e.get('team') == c['team'] and e['type'] in ('FREE_KICK', 'PENALTY_KICK') and 0 <= c['t']-float(e['t']) <= SET_PIECE_S:
            set_piece = 'penalty' if e['type'] == 'PENALTY_KICK' else 'free_kick'
    shooter = None
    if f.get('ctlPid') is not None and f.get('ctlTeam') == c['team'] and f.get('ctlBefore') is not None and f['ctlBefore'] <= CTL_LOOK_S:
        shooter = _label(data, f['ctlPid'])
    return {'t': round(c['t'], 2), 'team': c['team'], 'goal': 'R' if c['gx'] > 0 else 'L', 'x': round(c['x'], 1), 'y': round(c['y'], 1),
            'depth': _f(depth, 1), 'lateral': _f(lat, 1), 'dist': _f(c['dist'], 1), 'inBox': bool(in_box), 'speed': _f(c['speed'], 1),
            'tier': tier, 'outcome': outcome, 'setPiece': set_piece, 'shooter': shooter, 'evidence': evidence,
            'window': _window(c['t'])}


def shots(T, data, engine, state):
    """[shot] in time order: the state's goals, the likely and the possible shots (see the module doc)."""
    ball = _Ball(T)
    events = sorted((e for e in (state or {}).get('events') or [] if e.get('status') != 'removed'), key=lambda e: float(e['t']))
    state_at = _state_lookup((state or {}).get('timeline') or [])
    cands = strikes(ball, data)
    feats = [_features(ball, data, engine, c, state_at, events) for c in cands]
    restarts = []
    for c in cands:
        nxt = next((e for e in events if 0 <= float(e['t'])-c['t'] <= RESTART_S and e['type'] in
                    ('GOAL_KICK', 'CORNER_KICK', 'GOAL', 'THROW_IN', 'FREE_KICK', 'UNKNOWN_RESTART', 'KICK_OFF', 'PENALTY_KICK')), None)
        restarts.append(nxt['type'] if nxt else None)
    out, used = [], set()
    # the goals: the scoring team's last strike towards that goal before the GOAL event
    for e in events:
        if e['type'] != 'GOAL' or e.get('team') not in TEAMS:
            continue
        tg = float(e['t'])
        mine = [k for k, c in enumerate(cands) if c['team'] == e['team'] and tg-GOAL_STRIKE_S <= c['t'] <= tg+1.0 and k not in used]
        if mine:
            k = mine[-1]
            for q in mine:
                used.add(q)
            c, f = cands[k], feats[k]
            shot = _shot(data, engine, c, f, 'goal', 'goal', events, 'The match state has a goal here.')
            shot['goalTime'] = round(tg, 2)
            shot['window'] = _window(c['t'])
            shot['window']['t1'] = round(max(shot['window']['t1'], tg+2.0), 2)
            out.append(shot)
        else:
            out.append({'t': round(tg-1.0, 2), 'team': e['team'], 'goal': None, 'x': None, 'y': None, 'depth': None, 'lateral': None,
                        'dist': None, 'inBox': None, 'speed': None, 'tier': 'goal', 'outcome': 'goal', 'setPiece': None, 'shooter': None,
                        'evidence': 'The match state has a goal here; the strike was not seen.', 'goalTime': round(tg, 2),
                        'window': {'t0': round(max(0.0, tg-8.0), 2), 't1': round(tg+2.0, 2), 'key': round(tg-1.0, 2)}})
    goal_times = [(float(e['t']), e.get('team')) for e in events if e['type'] == 'GOAL']
    for k, (c, f) in enumerate(zip(cands, feats)):
        if k in used:
            continue
        if any(team == c['team'] and tg-GOAL_LOOK_S <= c['t'] <= tg+1.0 for tg, team in goal_times):
            continue                                   # part of a goal's move: the goal stands for it
        tier, fast, held = classify(c, f)
        if tier is None:
            continue
        outcome = _outcome(dict(f, isGoal=False), restarts[k])
        out.append(_shot(data, engine, c, f, tier, outcome, events, _evidence(fast, held, f, outcome)))
    out.sort(key=lambda s: s['t'])
    return out


# ---------------------------------------------------------------- entries
def _box_reach(data, actions, ctx, s0, t_end):
    """How far inside the penalty area the team attacks the ball got (metres in from its nearest line; negative:
    outside) from sample s0 until t_end, stopping at a dead ball."""
    L = float(data.length)
    best, last = -math.inf, None
    for s in range(s0, data.samples):
        if float(data.t[s]) > t_end:
            break
        if not actions.tracked[s] or ctx.dir[s] == 0:
            continue
        if last is not None and actions._dead_between(last, s):
            break
        bx, by = float(data.ball[s][0]), float(data.ball[s][1])
        if not (math.isfinite(bx) and math.isfinite(by)):
            continue
        last = s
        best = max(best, min(float(ctx.depth(bx, s))-(L-BOX_DEPTH), BOX_HALF-abs(float(ctx.lateral(by, s)))))
    return best


def entries(data, engine):
    """[{t, team, zone ('third' | 'box'), channel, kept, depth, lateral, from, to}] in time order (see the module doc)."""
    A = engine.actions
    L, W = float(data.length), float(data.width)
    S = np.flatnonzero(A.tracked)
    controls = A.controls
    starts = np.array([c.t0 for c in controls]) if controls else np.zeros(0)
    ends = np.array([c.t1 for c in controls]) if controls else np.zeros(0)
    out = []
    for team in TEAMS:
        ctx = engine.ctx[team]
        for zone in ('third', 'box'):
            zone_depth = 2*L/3 if zone == 'third' else L-BOX_DEPTH
            last_s, last_inside, prev_inside = None, None, False
            for s in S:
                s = int(s)
                if ctx.dir[s] == 0:
                    continue
                bx, by = float(data.ball[s][0]), float(data.ball[s][1])
                if not (math.isfinite(bx) and math.isfinite(by)):
                    continue
                dep = float(ctx.depth(bx, s))
                lat = float(ctx.lateral(by, s))
                inside = dep >= zone_depth and (zone == 'third' or abs(lat) <= BOX_HALF)
                t = float(data.t[s])
                dead = last_s is not None and A._dead_between(last_s, s)
                if dead:
                    last_inside = None
                fresh = last_s is None or dead or t-float(data.t[last_s]) > ENTRY_GAP_S
                if inside and not fresh and not prev_inside and (last_inside is None or t-last_inside > ENTRY_OUT_S):
                    # whose: the last control spell before (ending within ENTRY_LOOK_S), else the first one after
                    k = int(np.searchsorted(starts, t, side='right'))-1
                    before = controls[k] if k >= 0 and t-float(ends[k]) <= ENTRY_LOOK_S else None
                    j = int(np.searchsorted(starts, t, side='right'))
                    after = controls[j] if j < len(controls) and float(starts[j])-t <= ENTRY_LOOK_S else None
                    who = before.team if before is not None else (after.team if after is not None else None)
                    if who == team and zone == 'box' and _box_reach(data, A, ctx, s, t+ENTRY_DEEP_S) < ENTRY_DEEP_M:
                        who = None                     # the ball only touched the line: not into the box
                    if who == team:
                        kept = False
                        for c in controls[max(0, j-1):]:
                            if c.t0 > t+ENTRY_KEEP_S:
                                break
                            if c.team == team and c.t1 >= t-.5:
                                b = A.ball(c.s1) or A.ball(c.s0)
                                if b is not None and float(ctx.depth(b[0], c.s1)) >= zone_depth:
                                    kept = True
                                    break
                        out.append({'t': round(t, 2), 'team': team, 'zone': zone, 'channel': channel(lat, W), 'kept': kept,
                                    'by': 'before' if before is not None else 'after',
                                    'depth': round(dep, 1), 'lateral': round(lat, 1),
                                    'from': [round(float(data.ball[last_s][0]), 1), round(float(data.ball[last_s][1]), 1)],
                                    'to': [round(bx, 1), round(by, 1)]})
                if inside:
                    last_inside = t
                prev_inside = inside
                last_s = s
    out.sort(key=lambda e: e['t'])
    return out


def entry_summary(items, teams=TEAMS):
    """{team: {zone: {total, kept, left, centre, right}}} of entries()."""
    out = {}
    for team in teams:
        out[team] = {}
        for zone in ('third', 'box'):
            sel = [e for e in items if e['team'] == team and e['zone'] == zone]
            row = {'total': len(sel), 'kept': sum(1 for e in sel if e['kept'])}
            for ch in ('left', 'centre', 'right'):
                row[ch] = sum(1 for e in sel if e['channel'] == ch)
            out[team][zone] = row
    return out


# ---------------------------------------------------------------- corners
def _corner_candidates(ball, data, events, raw=False):
    """Possible corner kicks: the ball still near a corner point and then kicked, a corner layout (someone at a corner
    with a crowd in that penalty area), the state's CORNER_KICK events; one per CORNER_DEDUP_S, the ball's first.
    raw: (every signal at its own time, not merged; each corner point's layout bursts [[t0, t1]], gaps of
    CORNER_LAYOUT_GAP_S or less joined) for soccer/events/corners.py."""
    t, x, y, L, W = ball.t, ball.x, ball.y, ball.L, ball.W
    sp = np.asarray(ball.T['bspeed'], float)
    idx = ball.obs
    points = [(0.0, 0.0), (0.0, W), (L, 0.0), (L, W)]
    cands = []
    for cx, cy in points:
        near = idx[np.hypot(x[idx]-cx, y[idx]-cy) <= CORNER_NEAR_M]
        if not len(near):
            continue
        br = np.flatnonzero(np.diff(t[near]) > 1.0)
        for a, b in zip(np.r_[0, br+1], np.r_[br, len(near)-1]):
            seg = near[a:b+1]
            still = seg[np.isfinite(sp[seg]) & (sp[seg] < CORNER_STILL_MS)]
            if len(still) < 2 or t[still[-1]]-t[still[0]] < CORNER_STILL_S:
                continue
            after = idx[(t[idx] > t[still[-1]]) & (t[idx] <= t[still[-1]]+CORNER_KICK_S)]
            fast = after[np.isfinite(sp[after]) & (sp[after] >= CORNER_KICK_MS)]
            tk = float(t[fast[0]]) if len(fast) else float(t[still[-1]])
            cands.append({'t': tk, 'src': 'ball', 'corner': (cx, cy), 'kick': bool(len(fast))})
    last = {}
    bursts = {p: [] for p in points}
    for s in range(data.samples):
        r = data.rows(s)
        if r.stop == r.start:
            continue
        xs, ys = data.x[r], data.y[r]
        ts = float(data.t[s])
        for cx, cy in points:
            if np.any(np.hypot(xs-cx, ys-cy) <= CORNER_LAYOUT_M):
                inbox = int(np.sum((np.abs(xs-cx) <= BOX_DEPTH) & (np.abs(ys-W/2) <= BOX_HALF)))
                if inbox >= CORNER_CROWD:
                    if ts-last.get((cx, cy), -1e9) > CORNER_DEDUP_S:
                        cands.append({'t': ts, 'src': 'layout', 'corner': (cx, cy)})
                    last[(cx, cy)] = ts
                    b = bursts[(cx, cy)]
                    if b and ts-b[-1][1] <= CORNER_LAYOUT_GAP_S:
                        b[-1][1] = ts
                    else:
                        b.append([ts, ts])
    for e in events:
        if e['type'] == 'CORNER_KICK':
            cands.append({'t': float(e['t']), 'src': 'state', 'corner': None, 'team': e.get('team')})
    cands.sort(key=lambda c: c['t'])
    if raw:
        return cands, bursts
    out = []
    for c in cands:
        if out and c['t']-out[-1]['t'] <= CORNER_DEDUP_S:
            out[-1]['also'].append(c['src'])
            if c['src'] == 'ball' and out[-1]['src'] != 'ball':
                out[-1] = dict(c, also=out[-1]['also']+[out[-1]['src']])
            continue
        out.append(dict(c, also=[]))
    return out


def _corner_outcome(ball, data, engine, c, team, shot_list, events):
    """What came of a corner kicked at c['t'] by `team` (see the module doc): (outcome, evidence)."""
    t0 = c['t']
    if any(e['type'] == 'GOAL' and e.get('team') == team and 0 <= float(e['t'])-t0 <= CORNER_GOAL_S for e in events):
        return 'goal', 'The match state has a goal from it.'
    if any(s['team'] == team and s['tier'] in ('goal', 'likely') and 0 < s['t']-t0 <= CORNER_FOLLOW_S for s in shot_list):
        return 'shot', 'A shot followed within 10 s.'
    A = engine.actions
    after = [k for k in A.controls if k.t0 > t0+.2 and k.t0-t0 <= CORNER_FOLLOW_S]
    if after:
        first = after[0]
        b = A.ball(first.s0) or A.ball(first.s1)
        if first.team == team and b is not None and c.get('corner') is not None and math.hypot(b[0]-c['corner'][0], b[1]-c['corner'][1]) <= CORNER_SHORT_M:
            return 'short', 'Played short: a team-mate near the corner had the ball first.'
        ctx = engine.ctx.get(team)
        for k in after:
            if k.t0-t0 > CORNER_KEPT_S:
                break
            bk = A.ball(k.s0) or A.ball(k.s1)
            if k.team == team and bk is not None and ctx is not None and ctx.dir[k.s0] != 0:
                if float(ctx.depth(bk[0], k.s0)) >= float(data.length)-BOX_DEPTH and abs(float(ctx.lateral(bk[1], k.s0))) <= BOX_HALF:
                    return 'kept', 'The team had the ball in the penalty area afterwards.'
        for k in after:
            if k.t0-t0 > CORNER_CLEARED_S:
                break
            if k.team in TEAMS and k.team != team:
                return 'cleared', 'The other team had the ball next.'
    return 'unclear', ''


def corners(T, data, engine, state, shot_list, ball=None):
    """[{t, team, side, outcome, evidence, src, window}] in time order (see the module doc)."""
    ball = ball or _Ball(T)
    events = sorted((e for e in (state or {}).get('events') or [] if e.get('status') != 'removed'), key=lambda e: float(e['t']))
    out = []
    L = float(data.length)
    for c in _corner_candidates(ball, data, events):
        srcs = set([c['src']]+c.get('also', []))
        if 'state' not in srcs and not {'ball', 'layout'} <= srcs:
            continue                                   # one kind of evidence alone was most often something else
        s = data.sample_at(c['t'])
        per = data.periods[int(data.period[s])] if 0 <= int(data.period[s]) < len(data.periods) else {}
        a = per.get('attacksRight')
        if c.get('corner') is not None and a in TEAMS:
            team = a if c['corner'][0] > L/2 else ('B' if a == 'A' else 'A')
        else:
            team = c.get('team') if c.get('team') in TEAMS else None
        if team is None:
            continue
        side = None
        ctx = engine.ctx.get(team)
        if c.get('corner') is not None and ctx is not None and ctx.dir[s] != 0:
            side = 'left' if float(ctx.lateral(c['corner'][1], s)) > 0 else 'right'
        outcome, evidence = _corner_outcome(ball, data, engine, c, team, shot_list, events)
        window = {'t0': round(max(0.0, c['t']-CORNER_CLIP_BEFORE_S), 2), 't1': round(c['t']+CORNER_CLIP_AFTER_S, 2), 'key': round(c['t'], 2)}
        out.append({'t': round(c['t'], 2), 'team': team, 'side': side, 'outcome': outcome, 'evidence': evidence,
                    'src': sorted(srcs), 'window': window})
    return out


# ---------------------------------------------------------------- the whole analysis
def analyse(T, data, engine, state):
    """The match's attacking analysis for the page (attacking.js): pitch, halves, shots, corners, entries, their
    summaries per team, the coverage and the notes; since VERSION '2' the shots, corners, key passes, assists,
    important passes, offsides, xG and the unified event records come from the event layer (soccer/events: its rules
    replace SHOTS and CORNERS above, which shots() and corners() still compute), the entries from entries()."""
    from soccer import events as ev
    E = ev.analyse(T, data, engine, state)
    shot_list = sorted(E['shots']+E['possibleShots'], key=lambda s: s['t'])
    corner_list = E['corners']
    entry_list = entries(data, engine)
    halves = []
    for k, p in enumerate(data.periods):
        try:
            t0, t1 = float(p['start']), float(p['end'])
        except (KeyError, TypeError, ValueError):
            continue
        if t1 > t0:
            halves.append({'name': p.get('name') or f'period {k+1}', 't0': round(t0, 2), 't1': round(t1, 2)})
    A = engine.actions
    dt = float(np.median(np.diff(data.t))) if data.samples > 1 else 0.0
    live_s = float(np.sum(A.live))*dt if dt > 0 else None
    summary = {team: dict(E['summary'][team]) for team in TEAMS}
    notes = []
    if not halves:
        notes.append('The halves of this match were not found, so only the whole match can be shown.')
    if summary['A']['corners'] + summary['B']['corners'] == 0:
        notes.append('No corner was seen: a corner counts only when the ball is seen still by the flag and then kicked while '
                     'players crowd the penalty area (or the match state has it), which a distant camera often misses.')
    notes += E['notes']
    return {'version': VERSION, 'pitch': {'length': float(data.length), 'width': float(data.width)}, 'halves': halves,
            'shots': shot_list, 'corners': corner_list, 'entries': entry_list, 'entrySummary': entry_summary(entry_list),
            'summary': summary, 'coverage': {'tracked': tracked_share(data, A), 'liveSeconds': _f(live_s, 1)}, 'notes': notes,
            'keyPasses': E['keyPasses'], 'importantPasses': E['importantPasses'], 'offsides': E['offsides'],
            'events': E['events'], 'players': E['players'], 'xgModel': E['xgModel'], 'accuracy': E['accuracy'],
            'eventsVersion': E['version']}
