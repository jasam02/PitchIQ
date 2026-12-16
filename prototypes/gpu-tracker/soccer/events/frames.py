"""The ball and the people at the full frame rate, as the event layer reads them (soccer/events/__init__.py): the frame
table of possession v2 (fullmatch/possession_match.frame_table) with the match's MatchData beside it for the people's
names, teams and roles and for the halves' directions.

The ball. A frame's ball counts as SEEN when the tracker had it (bst 1), its place on the pitch is known (bx / by) and it
was not filled in between two sightings (borig 3, an interpolation: a straight line drawn by the tracker, not the
ball). Short stretches the track cannot reach (soccer/moments/actions.ball_islands: a spare ball, a boot, a marking)
are not the ball. Its velocity at a seen frame is fitted by least squares over the seen frames in the WIN_S before it
and, separately, in the WIN_S after it (at least MIN_N each, over at least .1 s); a TOUCH is a frame where the two
differ by TOUCH_DV or more and by most within NMS_S (a contact: a kick, a header, a deflection, a stop, a save).
The ball in the air is placed where its projection meets the grass, so only the ends of a flight are trusted, and a
camera low over the pitch makes a lofted ball look far faster than it is (amateur footage: tens of metres a second):
speeds are used as 'fast or not', never as measurements.

The people. nr_* (the people within a few metres of the ball per frame: their pitch distance and their image distance
to it, their team code 0 A / 1 B / -1 none / -2 role unknown / -3 a keeper without a team, whether a keeper's hands
held it) and rw_* (everyone placed on the pitch per frame). A raw track whose id starts with 'GK' is a goalkeeper's
(the tracker's role); its team is its own when known, else the team defending the goal on its side of the halfway line.
Persons: a raw track id names a person through the match's aliases (data.aliases -> data.index_of -> data.people).
"""
import math

import numpy as np

from soccer.moments.actions import ball_islands

WIN_S = .32
MIN_N = 3
TOUCH_DV = 4.0
NMS_S = .24


def _slopes(tt, vv, lo, hi):
    """Least-squares slope of vv over tt[lo:hi] per window; nan with fewer than MIN_N samples or under .1 s."""
    n = (hi-lo).astype(float)
    c = lambda a: np.r_[0.0, np.cumsum(a)]   # noqa: E731
    St, Sv, Stt, Stv = c(tt), c(vv), c(tt*tt), c(tt*vv)
    st, sv = St[hi]-St[lo], Sv[hi]-Sv[lo]
    stt, stv = Stt[hi]-Stt[lo], Stv[hi]-Stv[lo]
    den = n*stt-st*st
    out = np.full(len(lo), np.nan)
    ok = n >= MIN_N
    span = np.zeros(len(lo))
    span[ok] = tt[np.maximum(hi[ok]-1, 0)]-tt[lo[ok]]
    ok &= span >= .1
    ok &= den > 1e-12
    out[ok] = (n[ok]*stv[ok]-st[ok]*sv[ok])/den[ok]
    return out


def _with_defaults(T):
    """The table with the optional columns an older or a synthetic table may lack: the image distance of the people near
    the ball (none: the pitch distance alone), their raw tracks (none), everyone placed (nobody), the raw track names,
    the cuts (none)."""
    need = [k for k in ('nr_di', 'nr_raw', 'rw_start', 'rw_x', 'rw_y', 'rw_team', 'rw_raw', 'raw_ids', 'cut') if k not in T]
    if not need:
        return T
    T = dict(T)
    n_near = len(T['nr_dp'])
    n = len(T['t'])
    T.setdefault('nr_di', np.full(n_near, np.inf))
    T.setdefault('nr_raw', np.full(n_near, -1, np.int64))
    if 'rw_start' not in T:
        T['rw_start'] = np.zeros(n+1, np.int64)
        for k in ('rw_x', 'rw_y'):
            T[k] = np.zeros(0, float)
        T['rw_team'] = np.zeros(0, np.int8)
        T['rw_raw'] = np.zeros(0, np.int64)
    T.setdefault('raw_ids', [])
    T.setdefault('cut', np.zeros(n, bool))
    return T


class Frames:
    """The frame table read for events (see the module doc)."""

    def __init__(self, T, data):
        T = _with_defaults(T)
        self.T, self.data = T, data
        self.t = np.asarray(T['t'], float)
        self.n = len(self.t)
        self.x = np.asarray(T['bx'], float)
        self.y = np.asarray(T['by'], float)
        self.L, self.W = float(T['length']), float(T['width'])
        self.fps = float(T.get('fps') or 25.0)
        seen = (np.asarray(T['bst']) == 1) & np.isfinite(self.x) & np.isfinite(self.y)
        if 'borig' in T:
            seen &= np.asarray(T['borig']) != 3
        idx = np.flatnonzero(seen)
        if len(idx) > 1:
            seen[idx[ball_islands(self.t[idx], np.c_[self.x[idx], self.y[idx]])]] = False
        self.seen = seen
        self.oi = np.flatnonzero(seen)                  # the seen frames, in time order
        self.cut = np.asarray(T['cut'], bool) if 'cut' in T else np.zeros(self.n, bool)
        raw = [str(r) for r in (T.get('raw_ids') or [])]
        self.raw = raw
        self.raw_gk = np.array([r.startswith('GK') for r in raw]+[False])
        # raw track -> person index (MatchData), or -1
        aliases = getattr(data, 'aliases', {}) or {}
        index_of = getattr(data, 'index_of', {}) or {}
        self.raw_pid = np.array([index_of.get(aliases.get(r, r), -1) for r in raw]+[-1], int)
        self._velocity()

    # ---------------------------------------------------------------- the ball
    def _velocity(self):
        o = self.oi
        m = len(o)
        self.va = np.full((m, 2), np.nan)
        self.vb = np.full((m, 2), np.nan)
        if m < MIN_N:
            self.dv = np.zeros(m)
            self.sa = self.sb = np.full(m, np.nan)
            return
        to = self.t[o]
        tt = to-to[0]
        xo, yo = self.x[o], self.y[o]
        b_lo, b_hi = np.searchsorted(to, to-WIN_S, 'left'), np.searchsorted(to, to, 'right')
        a_lo, a_hi = np.searchsorted(to, to, 'left'), np.searchsorted(to, to+WIN_S, 'right')
        self.vb = np.c_[_slopes(tt, xo, b_lo, b_hi), _slopes(tt, yo, b_lo, b_hi)]
        self.va = np.c_[_slopes(tt, xo, a_lo, a_hi), _slopes(tt, yo, a_lo, a_hi)]
        dv = np.hypot(self.va[:, 0]-self.vb[:, 0], self.va[:, 1]-self.vb[:, 1])
        self.dv = np.where(np.isfinite(dv), dv, 0.0)
        self.sa = np.hypot(self.va[:, 0], self.va[:, 1])
        self.sb = np.hypot(self.vb[:, 0], self.vb[:, 1])

    def touches(self, dv_min=TOUCH_DV):
        """Positions in oi of the touches: the velocity changing by dv_min or more, the largest change within NMS_S."""
        o = self.oi
        if not len(o):
            return np.zeros(0, int)
        to = self.t[o]
        keep = []
        for q in np.flatnonzero(self.dv >= dv_min):
            lo, hi = np.searchsorted(to, to[q]-NMS_S), np.searchsorted(to, to[q]+NMS_S, 'right')
            if self.dv[q] < self.dv[lo:hi].max()-1e-9:
                continue
            if keep and to[q]-to[keep[-1]] < NMS_S:
                continue
            keep.append(int(q))
        return np.array(keep, int)

    def frame(self, t):
        """The frame index at or just after time t (clipped)."""
        return int(np.clip(np.searchsorted(self.t, t), 0, max(self.n-1, 0)))

    def seen_between(self, t0, t1):
        """Positions in oi of the seen frames with t0 <= t <= t1."""
        to = self.t[self.oi]
        return np.arange(np.searchsorted(to, t0, 'left'), np.searchsorted(to, t1, 'right'))

    def ball_at(self, t, within=.2):
        """(x, y) of the seen ball nearest to time t within `within` seconds, or None."""
        to = self.t[self.oi]
        if not len(to):
            return None
        k = int(np.searchsorted(to, t))
        best = None
        for q in (k-1, k):
            if 0 <= q < len(to) and abs(to[q]-t) <= within and (best is None or abs(to[q]-t) < abs(to[best]-t)):
                best = q
        if best is None:
            return None
        i = self.oi[best]
        return float(self.x[i]), float(self.y[i])

    # ---------------------------------------------------------------- the halves
    def period_at(self, t):
        for p in self.data.periods:
            try:
                if float(p['start']) <= t < float(p['end']):
                    return p
            except (KeyError, TypeError, ValueError):
                continue
        return None

    def attacker_of(self, goal_x, t):
        """'A' / 'B': the team attacking the goal on goal_x (0 or the length) at time t, or None."""
        p = self.period_at(t)
        a = (p or {}).get('attacksRight')
        if a not in ('A', 'B'):
            return None
        return a if goal_x > self.L/2 else ('B' if a == 'A' else 'A')

    def goal_of(self, team, t):
        """The goal line (0 or the length) `team` attacks at time t, or None."""
        p = self.period_at(t)
        a = (p or {}).get('attacksRight')
        if a not in ('A', 'B') or team not in ('A', 'B'):
            return None
        return self.L if a == team else 0.0

    # ---------------------------------------------------------------- the people
    def keeper_team(self, code, x, t):
        """The team code (0 / 1) of a keeper: their own, else the team defending the goal on their side of the pitch."""
        if code in (0, 1):
            return code
        if not math.isfinite(x):
            return -9
        team = self.attacker_of(0.0 if x > self.L/2 else self.L, t)   # the team attacking the OTHER goal defends this one
        return {'A': 0, 'B': 1}.get(team, -9)

    def near(self, i):
        """The people within reach of the ball at frame i: [{d, dp, team, gk, hands, x, y, raw, pid}] (d: the smaller of
        the pitch and the image distance; a keeper's team resolved)."""
        T = self.T
        a, b = int(T['nr_start'][i]), int(T['nr_start'][i+1])
        out = []
        for k in range(a, b):
            dp, di = float(T['nr_dp'][k]), float(T['nr_di'][k])
            d = min(dp if math.isfinite(dp) else math.inf, di if math.isfinite(di) else math.inf)
            if not math.isfinite(d):
                continue
            r = int(T['nr_raw'][k])
            gk = bool(self.raw_gk[r]) if r >= 0 else False
            code = int(T['nr_team'][k])
            x, y = float(T['nr_x'][k]), float(T['nr_y'][k])
            if gk or code == -3:
                gk = True
                code = self.keeper_team(code, x, float(self.t[i]))
            out.append({'d': d, 'dp': dp, 'team': code, 'gk': gk, 'hands': bool(T['nr_hands'][k]), 'x': x, 'y': y, 'raw': r,
                        'pid': int(self.raw_pid[r]) if r >= 0 else -1})
        return out

    def players(self, i):
        """Everyone placed at frame i: (x, y, team code (keepers resolved), keeper flag, raw index) arrays."""
        T = self.T
        a, b = int(T['rw_start'][i]), int(T['rw_start'][i+1])
        x = np.asarray(T['rw_x'][a:b], float)
        y = np.asarray(T['rw_y'][a:b], float)
        team = np.asarray(T['rw_team'][a:b], int).copy()
        raw = np.asarray(T['rw_raw'][a:b], int)
        gk = np.array([bool(self.raw_gk[r]) if r >= 0 else False for r in raw], bool) | (team == -3)
        for k in np.flatnonzero(gk):
            team[k] = self.keeper_team(int(team[k]), float(x[k]), float(self.t[i]))
        return x, y, team, gk, raw

    def person(self, raw):
        """{'pid', 'id', 'label', 'team', 'keeper'} of a raw track, or None."""
        if raw is None or raw < 0 or raw >= len(self.raw):
            return None
        pid = int(self.raw_pid[raw])
        if pid < 0 or pid >= len(self.data.people):
            return {'pid': None, 'id': None, 'label': None, 'raw': self.raw[raw], 'keeper': bool(self.raw_gk[raw])}
        p = self.data.people[pid]
        return {'pid': pid, 'id': p.get('id'), 'label': p.get('display') or None, 'team': p.get('team'),
                'keeper': p.get('role') == 'GOALKEEPER', 'raw': self.raw[raw]}
