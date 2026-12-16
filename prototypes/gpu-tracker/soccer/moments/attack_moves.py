"""Goal Analysis V4, attacking movement: the runs of the scoring team before a goal, the passes that found them, the
space those runs attacked, the timing between run and pass and how the defenders responded. Read from goal_sequence.py's
frames (the goal window at about 15 frames a second from the match's saved views; nothing is re-run) and judged only on
what the ball and the players were seen doing. goal_sequence.Sequence turns the result into nodes (one per combination,
run or line-breaking pass, with the defenders' side of it), goal_review.py into the replay's pauses and drawings.

UNSEEN TOUCHES (flight_spells). A pass is normally read between two players each seen with the ball at their feet
(goal_sequence.actions). When the tracker had lost the ball while a player had it, that touch is not seen and the pass
was lost too ('the ball changed hands, out of sight'). Here, when the ball comes out of such a gap in flight (seen on
FLIGHT_MIN_FRAMES frames or more, at FLIGHT_MS or faster, on a straight line: FLIGHT_STRAIGHT_M) and ends at a player's
feet, its flight is traced back at its own speed for up to FLIGHT_BACK_S: the one team-mate of the receiver whose feet it
passes within RELEASE_M is the passer and that moment the release, both 'inferred' (the touch itself was not seen). No
passer is named when an opponent was within RIVAL_MARGIN_M as near that point (a deflection or a block look the same; a
tackle won just before the pass leaves the loser a little farther away),
when a second team-mate fits within SECOND_M of the best, or when the receiver is the best fit (the ball pushed ahead).

RUNS (runs). Every stretch a scoring-team player without the ball ran from just before the attack began to the strike:
RUN_MOVE_MS or faster start to end over RUN_WIN_S, lasting RUN_MIN_S and covering RUN_MIN_M or more start to end, never
across a jump of the track and at most goal_sequence.HUMAN_MAX_MS. A run is named only for what it did, measured against
the defenders placed on the pitch at the time (never against a formation): IN BEHIND (ended deeper than the deepest
outfield defender, having started level or in front), BETWEEN two defenders (passed level with and then beyond two
defenders GAP_MIN_M to GAP_MAX_M apart on either side of it), DIAGONAL (DIAG_LO to DIAG_HI degrees off the attacking
direction, DIAG_M or more both forward and across), SEPARATION (the defender nearest at its start, within MARK_M, ended
SEPARATION_M or more further away), a passing OPTION or SUPPORT (an open lane from the ball carrier at its end: no
defender within LANE_M of the line; ahead of the carrier an option, alongside within SUPPORT_M support), OVERLAP and
UNDERLAP (from behind the ball carrier to OVERLAP_AHEAD_M ahead of them, on the touchline side or the inside), a
TRANSITION run (started within TRANSITION_S of the team winning the ball, accelerating from under ACCEL_FROM_MS to
ACCEL_TO_MS), and movement that DREW A DEFENDER (a defender near the runner followed it DREW_FOLLOW_M or more and a
team-mate then received or carried the ball where that defender had been). A forward run that did none of these is not
reported: running towards goal is not by itself a good movement. A deliberate decoy is never said (intent is not seen):
'movement that drew a defender'. Every claim about space behind or between defenders needs that area in the camera's view
(the frame's pitch footprint); otherwise the words say 'the defenders in view'.

PASSES (pass_facts). For each pass of the scoring team in the attack (goal_sequence's, with the touches traced above):
the release and the reception, where the receiver was at the release and how the ball arrived (INTO THE PATH: AHEAD_M or
more ahead of a moving receiver along the run; TO FEET: within FEET_M of where the receiver stood; BEHIND the runner:
BEHIND_RUNNER_M or more back along the run), the lane at the release (any defender who could reach the ball's line in
time at DEF_MS, with REACH_SLACK_S: open or contestable), the defenders the ball went past (goal-side of the ball at the
release, behind it at the reception: BYPASS_M), and whether it was received beyond the deepest defender. A THROUGH BALL
is a pass into the path of a runner received beyond the line; a LINE-BREAKING pass went past two defenders or more,
including one of the back line, to a team-mate who kept it; a forward pass that did neither is called a forward pass.

COMBINATIONS (combinations). A pass and a run of its receiver are one combination when the run was under way at the
release or ended at most LINK_BEFORE_S before it (it began no later than just after the release). Its timing is read, never assumed from the goal: IN STRIDE (the receiver running at the release, the ball
into the path or close to it, the receiver still at KEPT_SPEED of that speed when it arrived), RUN EARLY (the runner
stood WAIT_S or more before the release after running), BEHIND THE RUNNER (the ball arrived behind the run), TO FEET (the
receiver had stopped). A THIRD-MAN run is named only when the run began before an earlier pass between two team-mates
and the second of them then found the runner (two passes seen or traced). Separate evidence words per part (run, pass,
passer, receiver, space, timing, defending): 'observed', 'inferred', 'estimated', 'not measured'.

DEFENDING (defending). For each combination: the runner's MARKER (the nearest defender at the run's start within
MARK_M): tracked the run (within TRACK_M at the reception), lost it (SEPARATION_M or more further away having moved under
RUN_MOVE_MS: did not go with it), or was outpaced (ran with it and was beaten for pace: never blamed); the COVER (a
defender goal-side of the reception within COVER_M, COVER_SIDE_M across); a defender who STEPPED OUT (STEP_OUT_M or more
towards the ball in the STEP_OUT_S before the release, the ball then received within DREW_USED_M of where they had
been); a defender who NARROWED the lane (within NARROW_M of the ball's line). A tracked run with a narrow lane is 'a good
pass beat reasonable defending', not a defensive error. Offside is never judged from these positions.

Nothing here measures pass weight, a touch, body shape, a scan or intent, and no exact 'ideal position' is drawn: the
drawn space is the area between the real defenders' positions at the release, the drawn run the runner's observed path.
"""
import math

import numpy as np

from . import goal_sequence as gq
from . import voice as vc

VERSION = '1'
# ---------------------------------------------------------------- unseen touches
FLIGHT_MIN_FRAMES = 3
FLIGHT_MS = 6.0
FLIGHT_STRAIGHT_M = 1.2
FLIGHT_BACK_S = 1.2
RELEASE_M = 2.0
RIVAL_MARGIN_M = .75        # an opponent no farther than this beyond the passer from the traced touch: it may have been theirs
SECOND_M = .75
# ---------------------------------------------------------------- runs
RUN_WIN_S = 1.0
RUN_MOVE_MS = 4.0
RUN_MIN_S = 1.2
RUN_MIN_M = 6.0
RUN_GAP_S = .4
RUN_BACK_S = 3.0           # runs are read from this long before the attack began (one under way when the ball was won)
HELD_SHARE = .4
LINE_BAND_M = 8.0          # outfield defenders this close in depth to the deepest one are its line
BEHIND_M = .5
LEVEL_M = 3.0              # a defender this close in depth to the runner is level with them
GAP_MIN_M, GAP_MAX_M = 4.0, 18.0
GOAL_SIDE_M = 1.0          # the two defenders of a gap stand this much nearer their goal than the ball (a defending pair,
                           # not opponents caught upfield)
RELEVANT_M = 30.0          # a run named alone ends this close to the ball (one far from the play did not shape the chance)
DIAG_LO, DIAG_HI, DIAG_M = 25.0, 70.0, 5.0
SUPPORT_M = 15.0
LANE_M = 2.0
LANE_ROUGH_M = 3.0         # ... on a frame registered weaker than SURE_CALIB
SURE_CALIB = .8            # the overlay's 'world' threshold (soccer/moments/overlay.py): positions trusted to about a metre
SPACE_M = 4.0
SEPARATION_M = 3.0
MARK_M = 5.0
TRACK_M = 3.0
OVERLAP_AHEAD_M = 2.0
OVERLAP_SIDE_M = 2.0
TRANSITION_S = 2.0
ACCEL_FROM_MS, ACCEL_TO_MS = 3.0, 5.0
DREW_FOLLOW_M = 4.0
DREW_USED_M = 6.0
DREW_USED_S = 3.0
# ---------------------------------------------------------------- passes, combinations, defending
AHEAD_M = 2.0
THROUGH_AHEAD_M = 4.0       # a forward pass past a defender played this far ahead of the moving receiver: a through ball
THROUGH_MARK_BAND_M = .5    # ... unless a defender this little or more goal-side of the receiver stood within MARK_M of him
                            # at the reception without the receiver running past him (momentum): a pass into a marked run
FEET_M = 2.0
BEHIND_RUNNER_M = 1.5
MOVING_MS = 2.5
KEPT_SPEED = .6
STOPPED_MS = 2.0
LINK_BEFORE_S = 2.0        # a run counts for a pass when it was under way at the release or ended at most this long before it
WAIT_S = .8
DEF_MS = 6.5
REACH_SLACK_S = .3
BYPASS_M = 1.0
NARROW_M = 3.0
COVER_M = 15.0
COVER_SIDE_M = 8.0
STEP_OUT_M = 3.0
STEP_OUT_S = 2.5
THIRD_MAN_S = 4.0
SPACE_BACK_M = 10.0
VIEW_PROBE_M = 6.0
LANE_FROM_M, LANE_TO_M = 2.0, 1.5   # the lane is the ball's line beyond this far from the passer and short of the receiver
PRESSURE_M = 2.5                    # a defender this close to the passer at the release: the pass was played under pressure
MOMENTUM_MS = 5.0                   # the receiver going this fast towards goal when the ball arrived ...
MOMENTUM_GAP_MS = 2.0               # ... and the nearest defender at least this much slower that way: momentum


# ======================================================================================== geometry
def _dist(a, b):
    if a is None or b is None:
        return None
    return math.hypot(a[0]-b[0], a[1]-b[1])


def _unit(v):
    if v is None:
        return None
    n = math.hypot(v[0], v[1])
    return None if n < 1e-9 else (v[0]/n, v[1]/n)


def _seg(p, a, b):
    """(distance of p from the segment a-b, the position along it 0..1)."""
    ax, ay = b[0]-a[0], b[1]-a[1]
    n2 = ax*ax+ay*ay
    if n2 < 1e-9:
        return math.hypot(p[0]-a[0], p[1]-a[1]), 0.0
    u = max(0.0, min(1.0, ((p[0]-a[0])*ax+(p[1]-a[1])*ay)/n2))
    return math.hypot(p[0]-a[0]-u*ax, p[1]-a[1]-u*ay), u


def _inside(poly, p):
    """Whether p is inside the polygon (ray casting)."""
    ok = False
    n = len(poly)
    for i in range(n):
        (x0, y0), (x1, y1) = poly[i], poly[(i+1) % n]
        if (y0 > p[1]) != (y1 > p[1]) and p[0] < x0+(p[1]-y0)*(x1-x0)/(y1-y0):
            ok = not ok
    return ok


def _clip(p, L, W):
    return (min(max(float(p[0]), 0.0), L), min(max(float(p[1]), 0.0), W))


def in_view(F, k, pts):
    """True when every point lies inside the camera's footprint on the pitch at frame k, False when one does not, None
    when the footprint is not known (no views: nothing can be confirmed out of view either)."""
    views = getattr(F, 'view', None)
    if views is None or k >= len(views) or views[k] is None:
        return None
    return all(_inside(views[k], p) for p in pts)


# ======================================================================================== unseen touches
def _flight_fit(F, ks):
    """(position at the first frame, velocity) of the ball over frames ks fitted as a straight line at constant speed,
    or None when it is not straight (FLIGHT_STRAIGHT_M) or not fast (FLIGHT_MS)."""
    tt = F.t[ks]-F.t[ks[0]]
    xy = F.ball[ks]
    if np.ptp(tt) < .1:
        return None
    vx, x0 = np.polyfit(tt, xy[:, 0], 1)
    vy, y0 = np.polyfit(tt, xy[:, 1], 1)
    res = np.hypot(xy[:, 0]-(x0+vx*tt), xy[:, 1]-(y0+vy*tt))
    speed = math.hypot(vx, vy)
    if float(res.max()) > FLIGHT_STRAIGHT_M or speed < FLIGHT_MS or speed > gq.MAX_BALL_MS:
        return None
    return (float(x0), float(y0)), (float(vx), float(vy))


def flight_spells(F, sp, hold):
    """The spells with the passers of unseen touches added (see the module doc): a spell of one frame at the traced
    release, {'inferred': True, 'flight': facts}, in time order with the seen ones. F.flights keeps every traced flight
    (also those whose passer was the previous holder: their release time is the traced one)."""
    F.flights = []
    added = []
    for i, b in enumerate(sp):
        a = sp[i-1] if i > 0 else None
        k_lo = a['k1'] if a is not None else -1
        k = b['k0']-1
        ks = []
        while k > k_lo and F.ball_seen[k] and hold[k][0] is None and np.isfinite(F.ball[k, 0]):
            ks.append(k)
            k -= 1
        ks.reverse()
        if len(ks) < FLIGHT_MIN_FRAMES or ks[0]-1 <= k_lo or F.ball_seen[ks[0]-1]:
            continue                       # too short, or the ball was seen just before it: the touch was seen
        fit = _flight_fit(F, ks)
        if fit is None:
            continue
        (x0, y0), (vx, vy) = fit
        t_first = float(F.t[ks[0]])
        team = b['team']
        best = {}
        rivals = []
        k_from = max(k_lo+1, F.frame_at(t_first-FLIGHT_BACK_S))
        for kk in range(k_from, ks[0]):
            dt = float(F.t[kk])-t_first
            bp = (x0+vx*dt, y0+vy*dt)
            for p in F.people[kk]:
                if p['x'] is None:
                    continue
                d = math.hypot(p['x']-bp[0], p['y']-bp[1])
                if p['team'] == team:
                    if p['key'] not in best or d < best[p['key']][0]:
                        best[p['key']] = (d, kk, bp)
                else:
                    rivals.append((kk, d))
        if not best:
            continue
        order = sorted(best.items(), key=lambda kv: kv[1][0])
        key, (d, k_rel, bp) = order[0]
        if d > RELEASE_M or key == b['key']:
            continue
        if len(order) > 1 and order[1][1][0] <= d+SECOND_M:
            continue                       # two team-mates fit: who played it is not certain
        if any(kk == k_rel and dr <= d+RIVAL_MARGIN_M for kk, dr in rivals):
            continue                       # an opponent about as near the ball there: a deflection or a block look the same
        facts = {'releaseT': round(float(F.t[k_rel]), 3), 'tracedM': round(d, 2), 'flightFrames': len(ks),
                 'flightMs': round(math.hypot(vx, vy), 1), 'firstSeen': round(t_first, 3), 'passer': key, 'receiver': b['key']}
        F.flights.append(dict(facts, k=k_rel, previous=a['key'] if a is not None else None))
        if a is not None and a['key'] == key:
            continue                       # the previous holder: goal_sequence reads that pass already
        t_rel = float(F.t[k_rel])
        added.append({'key': key, 'team': team, 'k0': k_rel, 'k1': k_rel, 't0': t_rel, 't1': t_rel, 'frames': 1, 'contested': 0,
                      'inferred': True, 'flight': facts})
    if not added:
        return sp
    return sorted(list(sp)+added, key=lambda s: (s['t0'], s['k0']))


# ======================================================================================== tracks
def _track(F, key, t0, t1):
    """(frame indices, times, positions) of a person's placed positions in [t0, t1], one-frame spikes smoothed, or None."""
    tr = F.tracks.get(key)
    if tr is None:
        return None
    ok = np.isfinite(tr['xy'][:, 0])
    kk, xy = tr['k'][ok], tr['xy'][ok]
    tt = F.t[kk]
    sel = (tt >= t0) & (tt <= t1)
    kk, xy, tt = kk[sel], xy[sel], tt[sel]
    if len(kk) < 4:
        return None
    return kk, tt, gq._despiked(xy, tt)


def _window_speeds(tt, xy, jumped):
    """Per position, the speed start to end over RUN_WIN_S centred on it (NaN when shorter than .4 s or a jump inside)."""
    n = len(tt)
    out = np.full(n, np.nan)
    lo = np.searchsorted(tt, tt-RUN_WIN_S/2, side='left')
    hi = np.searchsorted(tt, tt+RUN_WIN_S/2, side='right')-1
    for i in range(n):
        a, b = int(lo[i]), int(hi[i])
        if b <= a or tt[b]-tt[a] < .4 or jumped[b]-jumped[a] > 0:
            continue
        out[i] = math.hypot(xy[b, 0]-xy[a, 0], xy[b, 1]-xy[a, 1])/(tt[b]-tt[a])
    return out


def speed_at(F, key, t, half_s=.5):
    """A person's speed (m/s, start to end over half_s either side of t), or None."""
    k = F.frame_at(t)
    v = F.velocity(key, k, half_s)
    return None if v is None else math.hypot(v[0], v[1])


# ======================================================================================== the defending shape
class Shape:
    """The defending team's outfield players placed at one frame, their back line and what lies around a point."""

    def __init__(self, seq, k):
        self.seq, self.k = seq, k
        self.defs = [p for p in seq.F.people[k] if p['team'] == seq.opp and p['role'] != 'GOALKEEPER' and p['x'] is not None]
        self.depth = {p['key']: seq.geo.depth(seq.team, p['x']) for p in self.defs}
        self.last = max(self.depth.values()) if self.depth else None
        self.line = sorted((p for p in self.defs if self.depth[p['key']] >= self.last-LINE_BAND_M), key=lambda p: p['y']) \
            if self.defs else []

    def pos(self, key):
        return next(((p['x'], p['y']) for p in self.defs if p['key'] == key), None)

    def nearest(self, pt, exclude=()):
        best = None
        for p in self.defs:
            if p['key'] in exclude:
                continue
            d = math.hypot(p['x']-pt[0], p['y']-pt[1])
            if best is None or d < best[0]:
                best = (d, p['key'])
        return best

    def goal_side(self, pt, within):
        """(distance, key) of the nearest defender goal-side of pt (no more than THROUGH_MARK_BAND_M less deep) and
        within `within` metres of it, or None."""
        geo, team = self.seq.geo, self.seq.team
        d_pt = geo.depth(team, pt[0])
        best = None
        for p in self.defs:
            d = math.hypot(p['x']-pt[0], p['y']-pt[1])
            if d <= within and self.depth[p['key']] >= d_pt-THROUGH_MARK_BAND_M and (best is None or d < best[0]):
                best = (d, p['key'])
        return best

    def behind_line(self, pt):
        return self.last is not None and self.seq.geo.depth(self.seq.team, pt[0]) > self.last+BEHIND_M

    def lane_open(self, a, b):
        """No defender within LANE_M of the line a-b (between its ends); LANE_ROUGH_M on a frame whose registration is
        weaker than SURE_CALIB (positions a few metres off: a defender near the line may be on it)."""
        calib = getattr(self.seq.F, 'calib', None)
        margin = LANE_M if calib is None or self.k >= len(calib) or calib[self.k] >= SURE_CALIB else LANE_ROUGH_M
        for p in self.defs:
            d, u = _seg((p['x'], p['y']), a, b)
            if .05 < u < .95 and d < margin:
                return False
        return True

    def level_pair(self, pt):
        """The nearest defender on either side of pt (across the pitch) among those level with it (LEVEL_M in depth),
        GAP_MIN_M to GAP_MAX_M apart: (left key, right key, gap) or None."""
        geo, team = self.seq.geo, self.seq.team
        dp = geo.depth(team, pt[0])
        lv = [p for p in self.defs if abs(self.depth[p['key']]-dp) <= LEVEL_M]
        left = min((p for p in lv if p['y'] < pt[1]), key=lambda p: pt[1]-p['y'], default=None)
        right = min((p for p in lv if p['y'] > pt[1]), key=lambda p: p['y']-pt[1], default=None)
        if left is None or right is None:
            return None
        gap = math.hypot(left['x']-right['x'], left['y']-right['y'])
        if not (GAP_MIN_M <= gap <= GAP_MAX_M):
            return None
        return left['key'], right['key'], gap


def _goal_dir(seq):
    return (float(seq.geo.sign[seq.team]), 0.0)


# ======================================================================================== runs
def runs(seq):
    """The scoring team's runs without the ball (see the module doc), each a dict with what it did ('kinds') and its
    measurements, in time order."""
    F, team = seq.F, seq.team
    t_from = seq._play_from()-RUN_BACK_S       # a run can begin before the ball is won (lone runs that end before are left out)
    out = []
    for key, tr in F.tracks.items():
        if tr['team'] != team or tr['role'] == 'GOALKEEPER':
            continue
        T = _track(F, key, t_from, seq.t_strike)
        if T is None:
            continue
        kk, tt, xy = T
        jumped = np.concatenate([[0], np.cumsum(gq._jumps(xy, tt))])
        speeds = _window_speeds(tt, xy, jumped)
        moving = np.where(np.isfinite(speeds), speeds >= RUN_MOVE_MS, False)
        idx = np.flatnonzero(moving)
        if not len(idx):
            continue
        groups, start, prev = [], int(idx[0]), int(idx[0])
        for i in idx[1:]:
            i = int(i)
            if tt[i]-tt[prev] > RUN_GAP_S or jumped[i] != jumped[prev]:
                groups.append((start, prev))
                start = i
            prev = i
        groups.append((start, prev))
        held = [(s['t0'], s['t1']) for s in seq.sp if s['key'] == key]
        for g0, g1 in groups:
            # off the ball only: a run ends when its player gets the ball (what follows is a carry) and starts after they
            # have played it (pass and move)
            for i, j in _off_ball(tt, g0, g1, held):
                dur = float(tt[j]-tt[i])
                if dur < RUN_MIN_S:
                    continue
                metres = math.hypot(xy[j, 0]-xy[i, 0], xy[j, 1]-xy[i, 1])
                if metres < RUN_MIN_M or metres/dur > gq.HUMAN_MAX_MS:
                    continue
                if seq.held_by(key, float(tt[i]), float(tt[j])) > HELD_SHARE:
                    continue                # with the ball: a carry, not a run
                r = _describe(seq, key, kk, tt, xy, speeds, i, j)
                # named alone only for what it did (a direction is not a reason); every run is kept for the passes:
                # a pass into a run is judged with the pass (combinations)
                r['useful'] = bool(set(r['kinds'])-{'diagonal'})
                out.append(r)
    out.sort(key=lambda r: r['t0'])
    return out


def _off_ball(tt, i, j, held):
    """The pieces of the moving stretch [i, j] (indices into tt) when the player did not have the ball (held: their
    spells as (t0, t1))."""
    pieces = []
    a = i
    for h0, h1 in sorted(held):
        if h1 < tt[a] or h0 > tt[j]:
            continue
        b = int(np.searchsorted(tt, h0, side='right'))-1      # the last position at or before the reception
        if b > a:
            pieces.append((a, min(b, j)))
        a = int(np.searchsorted(tt, h1, side='left'))           # after the ball has gone again
        if a > j:
            return pieces
    if a < j:
        pieces.append((a, j))
    return pieces


def _carrier_at(seq, t, exclude=None):
    """The scoring team's ball holder at time t (a spell covering it), or None."""
    return next((s['key'] for s in seq.sp if s['team'] == seq.team and s['t0']-.2 <= t <= s['t1']+.2 and s['key'] != exclude), None)


def ball_at(seq, k):
    """Where the ball was at frame k: placed by the tracking, else at the feet of the scoring team's holder then; None."""
    F = seq.F
    if np.isfinite(F.ball[k, 0]):
        return (float(F.ball[k, 0]), float(F.ball[k, 1]))
    c = _carrier_at(seq, float(F.t[k]))
    return F.at(c, k, .4) if c is not None else None


def _describe(seq, key, kk, tt, xy, speeds, i, j):
    F, geo, team = seq.F, seq.geo, seq.team
    p0, p1 = (float(xy[i, 0]), float(xy[i, 1])), (float(xy[j, 0]), float(xy[j, 1]))
    t0, t1 = float(tt[i]), float(tt[j])
    k0, k1 = int(kk[i]), int(kk[j])
    fwd = geo.depth(team, p1[0])-geo.depth(team, p0[0])
    across = p1[1]-p0[1]
    top = float(np.nanmax(speeds[i:j+1])) if np.isfinite(speeds[i:j+1]).any() else None
    r = {'key': key, 't0': t0, 't1': t1, 'k0': k0, 'k1': k1, 'from': [round(p0[0], 1), round(p0[1], 1)],
         'to': [round(p1[0], 1), round(p1[1], 1)], 'metres': round(math.hypot(p1[0]-p0[0], p1[1]-p0[1]), 1),
         'forwardM': round(fwd, 1), 'acrossM': round(abs(across), 1), 'speedMs': round(math.hypot(p1[0]-p0[0], p1[1]-p0[1])/max(1e-6, t1-t0), 1),
         'topMs': None if top is None else round(top, 1), 'kinds': [], 'facts': {}, 'path': [(round(float(a), 2), round(float(b), 2)) for a, b in xy[i:j+1]],
         'pathT': [round(float(x), 3) for x in tt[i:j+1]]}
    kinds = r['kinds']
    # what the run did is judged from when the scoring team had the ball (before it, the opponents were attacking: running
    # past them is not attacking a defence); a run that started earlier keeps its start (combinations: under way already)
    t_play = seq._play_from()
    ia = i
    while ia < j and tt[ia] < t_play-.3:
        ia += 1
    pa_, ka, ta = (float(xy[ia, 0]), float(xy[ia, 1])), int(kk[ia]), float(tt[ia])
    long_enough = t1-ta >= 1.0
    r['facts']['judgedFromT'] = round(ta, 3)
    s0, s1 = Shape(seq, ka), Shape(seq, k1)
    b1 = ball_at(seq, k1)
    r['facts']['ballM'] = None if b1 is None else round(_dist(b1, p1), 1)
    # diagonal
    if fwd >= DIAG_M and abs(across) >= DIAG_M:
        ang = math.degrees(math.atan2(abs(across), fwd))
        if DIAG_LO <= ang <= DIAG_HI:
            kinds.append('diagonal')
            r['facts']['angle'] = round(ang)
    # in behind: started level or in front of the deepest defender, ended beyond it
    if long_enough and s1.last is not None and s1.behind_line(p1) and not s0.behind_line(pa_) and fwd > 0:
        probe = [_clip((p1[0]+geo.sign[team]*VIEW_PROBE_M, p1[1]+dy), geo.L, geo.W) for dy in (-VIEW_PROBE_M, 0.0, VIEW_PROBE_M)]
        seen = in_view(F, k1, probe)
        kinds.append('behind')
        r['facts']['behindInView'] = seen
        r['facts']['lineDefenders'] = len(s1.line)
    # between two defenders: level with a pair on either side at some frame, then beyond both
    for m in (range(ia, j+1) if long_enough else ()):
        pm = (float(xy[m, 0]), float(xy[m, 1]))
        sh = Shape(seq, int(kk[m]))
        pair = sh.level_pair(pm)
        if pair is None:
            continue
        left, right, gap = pair
        dl, dr = sh.depth[left], sh.depth[right]
        bm = ball_at(seq, int(kk[m]))
        if bm is None or min(dl, dr) < geo.depth(team, bm[0])+GOAL_SIDE_M:
            continue                    # not a defending pair: one of them was not between the ball and the goal
        # beyond both by the end of the run (their own positions then)
        el, er = s1.pos(left), s1.pos(right)
        dl1 = geo.depth(team, el[0]) if el else dl
        dr1 = geo.depth(team, er[0]) if er else dr
        if geo.depth(team, p1[0]) > max(dl1, dr1)+BEHIND_M:
            kinds.append('between')
            r['facts'].update(betweenT=round(float(tt[m]), 3), between=[left, right], gapM=round(gap, 1))
            break
    # separation from the defender nearest at the start, who tried to go with the run (moved its way): a marker who
    # left for something else (the ball carrier) gave the space away, the run did not win it
    near0 = s0.nearest(pa_) if long_enough else None
    if near0 is not None and near0[0] <= MARK_M:
        d_end = None
        q = s1.pos(near0[1])
        q0 = s0.pos(near0[1])
        if q is not None:
            d_end = _dist(q, p1)
        r['facts']['marker'] = near0[1]
        r['facts']['markerStartM'] = round(near0[0], 1)
        r['facts']['markerEndM'] = None if d_end is None else round(d_end, 1)
        mv = _unit((q[0]-q0[0], q[1]-q0[1])) if q is not None and q0 is not None and _dist(q0, q) >= 1.0 else None
        rv = _unit((p1[0]-pa_[0], p1[1]-pa_[1]))
        followed = mv is not None and rv is not None and mv[0]*rv[0]+mv[1]*rv[1] >= .5
        r['facts']['markerFollowed'] = followed
        if d_end is not None and d_end-near0[0] >= SEPARATION_M and followed:
            kinds.append('separation')
    # a passing option or support for the ball carrier at its end
    carrier = _carrier_at(seq, t1, exclude=key)
    cp = F.at(carrier, k1, .6) if carrier is not None else None
    if cp is not None:
        lane = s1.lane_open(cp, p1)
        ahead = geo.depth(team, p1[0])-geo.depth(team, cp[0])
        apart = _dist(cp, p1)
        r['facts'].update(carrier=carrier, laneOpen=lane, aheadOfCarrierM=round(ahead, 1), fromCarrierM=round(apart, 1))
        if lane and ahead >= OVERLAP_AHEAD_M and apart <= 40.0:
            kinds.append('option')
        elif lane and apart <= SUPPORT_M:
            kinds.append('support')
    # overlap / underlap round the ball carrier
    c0 = _carrier_at(seq, ta, exclude=key)
    if c0 is not None and c0 == carrier and long_enough:
        a0, a1 = F.at(c0, ka, .6), F.at(c0, k1, .6)
        if a0 is not None and a1 is not None and abs(pa_[1]-a0[1]) <= SUPPORT_M:
            behind0 = geo.depth(team, pa_[0]) <= geo.depth(team, a0[0])+.5
            ahead1 = geo.depth(team, p1[0]) >= geo.depth(team, a1[0])+OVERLAP_AHEAD_M
            if behind0 and ahead1:
                # where the runner went past the carrier: across the pitch, outside (touchline side) or inside
                mid = seq.geo.W/2
                for m in range(ia, j+1):
                    km = int(kk[m])
                    am = F.at(c0, km, .6)
                    if am is None or geo.depth(team, xy[m, 0]) < geo.depth(team, am[0]):
                        continue
                    out_r, out_c = abs(float(xy[m, 1])-mid), abs(am[1]-mid)
                    if out_r >= out_c+OVERLAP_SIDE_M:
                        kinds.append('overlap')
                    elif out_r <= out_c-OVERLAP_SIDE_M:
                        kinds.append('underlap')
                    r['facts']['overlapOf'] = c0
                    break
    # a transition run: from under ACCEL_FROM_MS to ACCEL_TO_MS just after the team won the ball
    c = seq.creation
    if c is not None and c['kind'] != 'restart' and c['team'] == team and c['t']-.5 <= t0 <= c['t']+TRANSITION_S:
        before = speed_at(F, key, t0-.5, .4)
        if (before is None or before < ACCEL_FROM_MS) and top is not None and top >= ACCEL_TO_MS and fwd >= RUN_MIN_M:
            kinds.append('transition')
    # drew a defender: a defender near the runner followed it, and a team-mate then used the space they had left
    for d in (s0.defs if long_enough else ()):
        dk = d['key']
        dp0 = (d['x'], d['y'])
        if _dist(dp0, pa_) > MARK_M+2.0:
            continue
        dp1 = s1.pos(dk)
        if dp1 is None or _dist(dp0, dp1) < DREW_FOLLOW_M or _dist(dp1, p1) > MARK_M+2.0:
            continue
        mv = _unit((dp1[0]-dp0[0], dp1[1]-dp0[1]))
        rv = _unit((p1[0]-pa_[0], p1[1]-pa_[1]))
        if mv is None or rv is None or mv[0]*rv[0]+mv[1]*rv[1] < .5:
            continue
        used = None
        for e in seq.ev:
            if e['team'] != team or e.get('actor') == key or not (ta <= e['t'] <= t1+DREW_USED_S):
                continue
            who = e['receiver'] if e['kind'] == 'pass' else e['actor'] if e['kind'] == 'carry' else None
            if who is None or who == key:
                continue
            ke = F.frame_at(e['t1'] if e['kind'] == 'pass' else e['t0'])
            wp = F.at(who, ke, .6)
            if wp is not None and _dist(wp, dp0) <= DREW_USED_M:
                used = (who, float(e['t1'] if e['kind'] == 'pass' else e['t0']))
                break
        if used is not None:
            kinds.append('drew')
            r['facts'].update(drew=dk, drewFor=used[0], drewT=round(used[1], 3))
            break
    # into space at its end (no defender within SPACE_M): only with another reason to name it
    n1 = s1.nearest(p1)
    r['facts']['nearestEndM'] = None if n1 is None else round(n1[0], 1)
    if n1 is not None and n1[0] >= SPACE_M and kinds:
        r['facts']['space'] = True
    return r


# ======================================================================================== passes
def pass_facts(seq, e):
    """The measurements of one pass of the scoring team (see the module doc), or None when its ends are not placed."""
    F, geo, team = seq.F, seq.geo, seq.team
    t_rel = float(e['facts'].get('releaseT') or e['t0'])
    t_rec = float(e['t1'])
    k_rel, k_rec = F.frame_at(t_rel), F.frame_at(t_rec)
    a, r = e['actor'], e['receiver']
    pa = F.at(a, k_rel, .6)
    r_rel = F.at(r, k_rel, .6)
    r_rec = F.at(r, k_rec, .6)
    if pa is None or r_rec is None:
        return None
    rec = tuple(F.ball[k_rec]) if np.isfinite(F.ball[k_rec, 0]) and _dist(tuple(F.ball[k_rec]), r_rec) <= 3.0 else r_rec
    v_rel = F.velocity(r, k_rel, .5)
    sp_rel = None if v_rel is None else math.hypot(*v_rel)
    sp_rec = speed_at(F, r, t_rec, .5)
    out = {'event': e, 'passer': a, 'receiver': r, 'tRel': t_rel, 'tRec': t_rec, 'kRel': k_rel, 'kRec': k_rec,
           'from': pa, 'to': rec, 'receiverAtRelease': r_rel, 'speedAtRelease': sp_rel, 'speedAtReception': sp_rec,
           'metres': _dist(pa, rec), 'forwardM': geo.depth(team, rec[0])-geo.depth(team, pa[0]),
           'releaseSeen': e['facts'].get('releaseSeen', True) is not False, 'tier': e['tier']}
    # how it arrived
    delivery = None
    if r_rel is not None:
        dirn = _unit(v_rel) if sp_rel is not None and sp_rel >= MOVING_MS else None
        if dirn is None:
            delivery = 'feet' if _dist(rec, r_rel) <= FEET_M+1.0 else 'moved'
        else:
            ahead = (rec[0]-r_rel[0])*dirn[0]+(rec[1]-r_rel[1])*dirn[1]
            out['aheadM'] = round(ahead, 1)
            delivery = 'path' if ahead >= AHEAD_M else 'behind' if ahead <= -BEHIND_RUNNER_M else 'near'
    out['delivery'] = delivery
    # the lane at the release: who could reach the ball's line in time, on its way (a defender at the passer's feet
    # presses the pass, one at the receiver's contests the reception: neither is the lane)
    s_rel, s_rec = Shape(seq, k_rel), Shape(seq, k_rec)
    travel = max(.05, t_rec-t_rel)
    length = max(.1, _dist(pa, rec) or .1)
    u_lo, u_hi = min(.5, LANE_FROM_M/length), max(.5, 1.0-LANE_TO_M/length)
    press = s_rel.nearest(pa, exclude=())
    out['passerPressedM'] = None if press is None else round(press[0], 1)
    out['underPressure'] = press is not None and press[0] <= PRESSURE_M
    reach, narrow = [], None
    for p in s_rel.defs:
        dp = (p['x'], p['y'])
        d, u = _seg(dp, pa, rec)
        if u <= u_lo or u >= u_hi:
            continue
        if narrow is None or d < narrow[0]:
            narrow = (d, p['key'])
        if d/DEF_MS <= u*travel+REACH_SLACK_S:
            reach.append(p['key'])
    out['laneOpen'] = not reach
    out['laneReach'] = reach
    out['narrowestM'] = None if narrow is None else round(narrow[0], 1)
    out['narrowest'] = None if narrow is None else narrow[1]
    # the defenders it went past and the back line
    bypass = []
    for p in s_rel.defs:
        d0 = s_rel.depth[p['key']]
        q = s_rec.pos(p['key'])
        if q is None:
            continue
        d1 = geo.depth(team, q[0])
        if d0 > geo.depth(team, pa[0])+BYPASS_M and d1 < geo.depth(team, rec[0])-BYPASS_M:
            bypass.append(p['key'])
    out['bypassed'] = bypass
    line_keys = {p['key'] for p in s_rel.line}
    out['lineKeys'] = [p['key'] for p in s_rel.line]
    out['beyondLine'] = s_rec.behind_line(rec)
    probe = [_clip((rec[0]+geo.sign[team]*VIEW_PROBE_M, rec[1]+dy), geo.L, geo.W) for dy in (-VIEW_PROBE_M, 0.0, VIEW_PROBE_M)]
    out['beyondInView'] = in_view(F, k_rec, probe) if out['beyondLine'] else None
    near = s_rec.nearest(rec)
    out['separationM'] = None if near is None else round(near[0], 1)
    out['nearestAtReception'] = None if near is None else near[1]
    # momentum: the receiver going towards goal at speed when the ball arrived, the nearest defender slower that way
    gx = float(geo.sign[team])
    v_rec = F.velocity(r, k_rec, .5)
    fwd = None if v_rec is None else v_rec[0]*gx
    out['forwardMsAtReception'] = None if fwd is None else round(fwd, 1)
    v_def = F.velocity(near[1], k_rec, .5) if near is not None else None
    d_fwd = None if v_def is None else v_def[0]*gx
    out['defenderMsAtReception'] = None if d_fwd is None else round(d_fwd, 1)
    out['momentum'] = bool(fwd is not None and fwd >= MOMENTUM_MS and near is not None and
                           (near[0] >= MARK_M or (d_fwd is not None and d_fwd <= fwd-MOMENTUM_GAP_MS)))
    # into the space ahead of a team-mate who ran on to it: played THROUGH_AHEAD_M or more ahead of the moving receiver
    # (or, his place at the release not known, received in full stride towards goal), forward, past a defender at least;
    # a pass to where the receiver already was is a line-breaking pass however many it went past (Bosnia 30:37, a ball
    # down the line the winger sprinted on to, against 25:33, the same kind of pass to a team-mate's feet)
    into_space = (delivery == 'path' and (out.get('aheadM') or 0) >= THROUGH_AHEAD_M) or \
        (delivery is None and fwd is not None and fwd >= MOMENTUM_MS)
    # ... and through: the receiver not still marked by a defender goal-side of him at the reception, unless he ran on to
    # it past that defender's speed (Bosnia 38:55: a pass into the winger's diagonal run whose marker followed him
    # goal-side, 2 m away at the reception: a pass into the run, not a through ball)
    marker = s_rec.goal_side(r_rec, MARK_M)
    out['goalSideMarkerM'] = None if marker is None else round(marker[0], 1)
    into_space = into_space and (marker is None or out['momentum'])
    if delivery == 'path' and out['beyondLine']:
        kind = 'through'
    elif into_space and bypass and out['forwardM'] >= gq.PROGRESSIVE_M:
        kind = 'through'
    elif len(bypass) >= 2 and line_keys & set(bypass):
        kind = 'line_break'
    elif len(bypass) >= 2:
        kind = 'between_lines'
    elif out['forwardM'] >= gq.PROGRESSIVE_M:
        kind = 'forward'
    else:
        kind = 'other'
    out['kind'] = kind
    return out


def passes(seq):
    """pass_facts of every pass of the scoring team from just before its attack began to the strike."""
    t_from = seq._play_from()-.5
    out = []
    for e in seq.ev:
        if e['kind'] != 'pass' or e['team'] != seq.team or e['t'] < t_from or e['t'] > seq.t_strike:
            continue
        f = pass_facts(seq, e)
        if f is not None:
            out.append(f)
    return out


# ======================================================================================== space at the release
def space_at(seq, p, run):
    """The space the runner attacked at the release of pass p: {'kind' 'between' / 'behind', 'polygon' (metres),
    'defenders', 'inView'} from the defenders' positions then, or None."""
    F, geo, team = seq.F, seq.geo, seq.team
    k = p['kRel']
    sh = Shape(seq, k)
    if not sh.defs:
        return None
    start = p['receiverAtRelease'] or (run['from'] if run else None)
    if start is None:
        return None
    rec = p['to']
    gd = (float(geo.sign[team]), 0.0)
    # between: the runner's way from the release to the reception crosses the segment between two neighbours of the line
    line = sh.line
    for a, b in zip(line, line[1:]):
        pa, pb = (a['x'], a['y']), (b['x'], b['y'])
        gap = _dist(pa, pb)
        if not (GAP_MIN_M <= gap <= GAP_MAX_M):
            continue
        if _crosses(start, rec, pa, pb):
            back = SPACE_BACK_M
            poly = [pa, pb, _clip((pb[0]+gd[0]*back, pb[1]), geo.L, geo.W), _clip((pa[0]+gd[0]*back, pa[1]), geo.L, geo.W)]
            return {'kind': 'between', 'polygon': poly, 'defenders': [a['key'], b['key']], 'gapM': round(gap, 1),
                    'inView': in_view(F, k, poly)}
    if sh.behind_line(rec):
        d_line = sh.last
        half = max(6.0, abs(rec[1]-start[1])/2+3.0)
        x_line = d_line if geo.sign[team] > 0 else geo.L-d_line
        x_far = rec[0]+gd[0]*4.0
        y0, y1 = min(rec[1], start[1])-3.0, max(rec[1], start[1])+3.0
        if y1-y0 < 2*half:
            c = (y0+y1)/2
            y0, y1 = c-half, c+half
        poly = [_clip(q, geo.L, geo.W) for q in ((x_line, y0), (x_line, y1), (x_far, y1), (x_far, y0))]
        flank = sorted(sh.line, key=lambda q: abs(q['y']-rec[1]))[:2]
        return {'kind': 'behind', 'polygon': poly, 'defenders': [q['key'] for q in flank], 'gapM': None, 'inView': in_view(F, k, poly)}
    return None


def _crosses(p1, p2, q1, q2):
    def side(a, b, c):
        return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
    d1, d2 = side(q1, q2, p1), side(q1, q2, p2)
    d3, d4 = side(p1, p2, q1), side(p1, p2, q2)
    return d1*d2 < 0 and d3*d4 < 0


# ======================================================================================== combinations
def combinations(seq, rs, ps):
    """Every pass of ps whose receiver's run (of rs) was under way at the release (see the module doc): {'pass', 'run',
    'timing', 'space', 'thirdMan', 'evidence', ...}."""
    out = []
    for p in ps:
        cands = [r for r in rs if r['key'] == p['receiver'] and r['t0'] <= p['tRel']+.5 and r['t1'] >= p['tRel']-LINK_BEFORE_S]
        if not cands:
            continue
        run = max(cands, key=lambda r: (r['t1'] >= p['tRel'], r['metres']))
        c = {'pass': p, 'run': run, 'key': f"c{len(out)+1}"}
        cr = seq.creation
        # the run under way before the ball was won (before the opponents' last sight of it): the passer who won it
        # found it at once
        c['runBeforeWin'] = bool(cr is not None and cr['team'] == seq.team and cr['kind'] in gq.TURNOVERS and
                                 cr['actor'] == p['passer'] and run['t0'] <= cr['t0']+.3)
        c['timing'] = _timing(seq, p, run)
        c['space'] = space_at(seq, p, run)
        c['thirdMan'] = _third_man(seq, p, run, ps)
        c['defending'] = defending(seq, p, run, c['space'])
        c['quality'] = _quality(c)
        c['evidence'] = _evidence(seq, c)
        out.append(c)
    return out


def _timing(seq, p, run):
    F = seq.F
    sp_rel, sp_rec = p['speedAtRelease'], p['speedAtReception']
    lead = p['tRel']-run['t0']
    waited = 0.0
    if run['t1'] < p['tRel']:
        k0, k1 = F.frame_at(run['t1']), F.frame_at(p['tRel'])
        for k in range(k0, k1):
            s = speed_at(F, run['key'], float(F.t[k]), .3)
            if s is not None and s < STOPPED_MS:
                waited += float(F.t[min(k+1, len(F.t)-1)]-F.t[k])
    kept = sp_rel is not None and sp_rec is not None and sp_rel >= MOVING_MS and sp_rec >= KEPT_SPEED*sp_rel
    if waited >= WAIT_S:
        verdict = 'run_early'
    elif p['delivery'] == 'behind':
        verdict = 'behind_runner'
    elif sp_rel is not None and sp_rel >= RUN_MOVE_MS-.5 and p['delivery'] in ('path', 'near') and kept:
        verdict = 'in_stride'
    elif p['delivery'] == 'feet':
        verdict = 'to_feet'
    else:
        verdict = 'unclear'
    return {'verdict': verdict, 'leadS': round(lead, 2), 'waitedS': round(waited, 2), 'keptSpeed': bool(kept),
            'speedAtRelease': None if sp_rel is None else round(sp_rel, 1),
            'speedAtReception': None if sp_rec is None else round(sp_rec, 1),
            'measured': p['releaseSeen'] and p['tier'] == 'observed'}


def _third_man(seq, p, run, ps):
    """The earlier pass between two team-mates that came before p, made while the runner was already running and by a
    different player than the one who then found the runner: (first passer, the link player) or None."""
    for q in ps:
        if q is p or q['receiver'] != p['passer'] or q['passer'] in (p['receiver'], p['passer']):
            continue
        if not (p['tRel']-THIRD_MAN_S <= q['tRel'] < p['tRel']) or q['tRec'] > p['tRel']+.05:
            continue
        if run['t0'] <= q['tRel']+.3:
            return {'first': q['passer'], 'link': q['receiver'], 'firstT': round(q['tRel'], 3)}
    return None


def _quality(c):
    """good: received in stride with an advantage measured at the reception (behind the line, SEPARATION_M clear, into
    the path, or the momentum towards goal); the eventual goal is never part of it."""
    p, t, sp = c['pass'], c['timing'], c['space']
    adv = p['beyondLine'] or (_space(p)) or p['delivery'] == 'path'
    good = t['verdict'] == 'in_stride' and (adv or p['momentum'])
    return {'good': bool(good), 'advantage': bool(adv), 'momentum': bool(p['momentum']),
            'spaceClaim': bool(sp is not None and sp.get('inView') is not False)}


def _evidence(seq, c):
    p, run, sp, d = c['pass'], c['run'], c['space'], c['defending'] or {}
    words = {'observed': 'observed', 'inferred': 'inferred', 'ambiguous': 'uncertain'}
    return {'run': 'observed (the runner placed on the pitch through the run)',
            'pass': words.get(p['tier'], p['tier']) + (' (the ball seen in flight and at the receiver; the touch itself not seen)'
                                                      if not p['releaseSeen'] else ''),
            'passer': 'observed (seen with the ball)' if p['releaseSeen'] else 'inferred (the ball\'s flight traced back to them)',
            'receiver': 'observed (seen with the ball)',
            'space': ('not measured' if sp is None else 'observed (all of it in the camera\'s view)' if sp.get('inView')
                      else 'partly out of the camera\'s view' if sp.get('inView') is False else 'measured (the view not known)'),
            'timing': 'measured (the release seen)' if c['timing']['measured'] else 'estimated (from the traced release)'
            if not p['releaseSeen'] else 'measured (the ball seen at both ends)',
            'defending': 'measured' if d.get('marker') is not None else 'not measured (no defender placed near the runner)'}


# ======================================================================================== defending
def defending(seq, p, run, space):
    """The defenders around one combination (see the module doc): marker, cover, a defender who stepped out, the lane,
    and a verdict ('beaten_good', 'not_tracked', 'stepped_out', 'no_cover') or None."""
    F, geo, team = seq.F, seq.geo, seq.team
    k_run, k_rel, k_rec = run['k0'], p['kRel'], p['kRec']
    s0, s_rel, s_rec = Shape(seq, k_run), Shape(seq, k_rel), Shape(seq, k_rec)
    start = (run['from'][0], run['from'][1])
    rec = p['to']
    out = {'marker': None, 'cover': None, 'stepped': None, 'narrowed': None, 'verdict': None}
    m = s0.nearest(start)
    if m is not None and m[0] <= MARK_M:
        key = m[1]
        q_rec = s_rec.pos(key)
        r_rec = F.at(run['key'], k_rec, .6)
        d_rec = _dist(q_rec, r_rec) if q_rec is not None and r_rec is not None else None
        sp = None
        q0 = s0.pos(key)
        if q0 is not None and q_rec is not None:
            sp = _dist(q0, q_rec)/max(.2, float(F.t[k_rec]-F.t[k_run]))
        state = None
        if d_rec is not None:
            if d_rec <= TRACK_M:
                state = 'tracked'
            elif d_rec-m[0] >= SEPARATION_M and q0 is not None and q_rec is not None:
                mv = _unit((q_rec[0]-q0[0], q_rec[1]-q0[1])) if _dist(q0, q_rec) >= 1.0 else None
                rv = _unit((r_rec[0]-start[0], r_rec[1]-start[1])) if r_rec is not None else None
                ball0 = p['from']
                if mv is not None and rv is not None and mv[0]*rv[0]+mv[1]*rv[1] >= .5:
                    state = 'outpaced' if sp is not None and sp >= RUN_MOVE_MS else 'lost'
                elif _dist(q_rec, ball0) is not None and _dist(q0, ball0) is not None and _dist(q0, ball0)-_dist(q_rec, ball0) >= STEP_OUT_M:
                    state = 'to_ball'          # went to the ball instead: a choice the tracking cannot judge
                elif sp is None or sp < RUN_MOVE_MS:
                    state = 'lost'
        out['marker'] = {'key': key, 'startM': round(m[0], 1), 'receptionM': None if d_rec is None else round(d_rec, 1),
                         'speedMs': None if sp is None else round(sp, 1), 'state': state}
    # cover: a defender goal-side of the reception, near enough
    best = None
    for q in s_rec.defs:
        if s_rec.depth[q['key']] <= geo.depth(team, rec[0])+.5:
            continue
        if abs(q['y']-rec[1]) > COVER_SIDE_M:
            continue
        d = _dist((q['x'], q['y']), rec)
        if d <= COVER_M and (best is None or d < best[0]):
            best = (d, q['key'])
    probe = [_clip((rec[0]+geo.sign[team]*VIEW_PROBE_M, rec[1]+dy), geo.L, geo.W) for dy in (-COVER_SIDE_M, 0.0, COVER_SIDE_M)]
    out['cover'] = {'key': best[1], 'metres': round(best[0], 1)} if best else {'key': None, 'inView': in_view(F, k_rec, probe)}
    # stepped out: a defender who moved towards the ball just before the release, the ball then received where they were
    k_back = F.frame_at(p['tRel']-STEP_OUT_S)
    s_back = Shape(seq, k_back)
    for q in s_back.defs:
        q1 = s_rel.pos(q['key'])
        if q1 is None:
            continue
        moved = s_back.depth[q['key']]-geo.depth(team, q1[0])     # towards the scoring team's own goal: stepping out
        if moved >= STEP_OUT_M and _dist((q['x'], q['y']), rec) <= DREW_USED_M+4.0:
            out['stepped'] = {'key': q['key'], 'movedM': round(moved, 1)}
            break
    if p['narrowestM'] is not None and p['narrowestM'] <= NARROW_M and p['laneOpen']:
        out['narrowed'] = {'key': p['narrowest'], 'metres': p['narrowestM']}
    mk = out['marker'] or {}
    covered = (out['cover'] or {}).get('key') is not None
    if mk.get('state') == 'tracked' and (out['narrowed'] or covered):
        out['verdict'] = 'beaten_good'
    elif mk.get('state') == 'lost':
        out['verdict'] = 'not_tracked'
    elif out['stepped'] is not None:
        out['verdict'] = 'stepped_out'
    elif not covered and (out['cover'] or {}).get('inView') and (p['beyondLine'] or (space or {}).get('kind') == 'between'):
        out['verdict'] = 'no_cover'
    return out


# ======================================================================================== the analysis
class Attack:
    """The attacking-movement analysis of one goal_sequence.Sequence: runs, passes, combinations, and which of the
    sequence's own events they describe (so the sequence tells each once)."""

    def __init__(self, seq):
        self.seq = seq
        self.runs = runs(seq)
        self.passes = passes(seq)
        self.combos = combinations(seq, self.runs, self.passes)
        self.combo_events = {id(c['pass']['event']) for c in self.combos}
        self.combo_runs = {id(c['run']) for c in self.combos}

    def lone_runs(self):
        """The runs no combination tells, the best few (value), the shooter's run into the strike left to the finish."""
        seq = self.seq
        shooter = seq.shot['actor'] if seq.shot is not None else None
        out = []
        t_play = seq._play_from()
        for r in self.runs:
            if id(r) in self.combo_runs or not r.get('useful') or r['t1'] < t_play:
                continue                      # a run over before the attack began belongs to the play before it
            bm = r['facts'].get('ballM')
            got = any(s['key'] == r['key'] and r['t1']-.1 <= s['t0'] <= r['t1']+1.5 for s in seq.sp)
            if not got and (bm is None or bm > RELEVANT_M):
                continue                      # far from the ball (or the ball nowhere known) at its end and the runner never
                                              # got it then: not shaping the chance
            if r['key'] == shooter and r['t1'] >= seq.t_strike-2.0:
                continue
            out.append(r)
        out.sort(key=lambda r: -run_value(r))
        return out[:2]

    def lone_passes(self):
        """Line-breaking passes and through balls that no combination tells."""
        return [p for p in self.passes if id(p['event']) not in self.combo_events and p['kind'] in ('through', 'line_break', 'between_lines')]


RUN_WEIGHT = {'behind': .2, 'between': .2, 'separation': .1, 'option': .1, 'overlap': .12, 'underlap': .12, 'drew': .15,
              'transition': .08, 'diagonal': .05, 'support': .04}


def run_value(r):
    return min(.8, .4+sum(RUN_WEIGHT.get(k, 0) for k in r['kinds']))


# ======================================================================================== words
def _mentions(seq):
    """First and later mentions of the sequence's people: voice.Mentions over the review's references (seq.ref: "Team
    A's left back" then "the left back"; a second unnamed team-mate is "a team-mate"), else the sequence's own names."""
    ref = getattr(seq, 'ref', None)
    if ref is not None:
        vm = vc.Mentions(ref=ref)

        def m(key, func=None, start=False):
            return seq.name(key) if key is None else vm(key, func, start=start)
        return m

    def plain(key, func=None, start=False):
        w = seq.name(key)
        return _cap(w) if start else w
    return plain


def describe_run(seq, r, band='intermediate'):
    """The run in words, without measurements or intent: 'a long diagonal run between two defenders'."""
    k = r['kinds']
    f = r['facts']
    kind = 'diagonal run' if 'diagonal' in k else 'overlapping run' if 'overlap' in k else 'underlapping run' if 'underlap' in k else 'run'
    size = {'a short run': 'short ', 'a run': '', 'a long run': 'long '}[vc.run(r['metres'])] if band != 'development' else ''
    word = f"{size}{kind}"
    head = f"{'an' if word[0] in 'aeiou' else 'a'} {word}"
    parts = []
    if 'between' in k:
        parts.append('between two defenders')
    if 'behind' in k:
        parts.append('beyond the defenders in view' if f.get('behindInView') is False else 'in behind the defence')
    elif f.get('space') and 'between' not in k:
        parts.append('into space')
    if 'overlap' in k:
        parts.append('round the ball carrier')
    elif 'underlap' in k:
        parts.append('inside the ball carrier')
    return head+(' '+' and '.join(parts) if parts else '')


def why_run(seq, r, band='intermediate', m=None):
    """Why the movement helped, from what it did (one or two reasons, no numbers)."""
    m = m or _mentions(seq)
    k, f = r['kinds'], r['facts']
    reasons = []
    if 'separation' in k:
        reasons.append('it lost the marker' if band == 'advanced' else f"it got away from {m(f['marker'], 'defender')}")
    if 'option' in k:
        reasons.append('it gave the ball carrier a forward pass with nobody in the way' if band != 'development'
                       else 'it gave a team-mate somewhere to pass forward')
    elif 'support' in k:
        reasons.append('it gave the ball carrier a pass with nobody in the way')
    if 'drew' in k:
        reasons.append(f"{m(f['drew'], 'defender')} followed it, and {m(f['drewFor'])} then had the ball in the space that "
                       f"defender had left")
    if 'behind' in k and f.get('behindInView') is not False:
        reasons.append('it stretched the back line' if band != 'development' else 'it made the defenders turn and run')
    if 'transition' in k and len(reasons) < 2:
        reasons.append('it started as soon as the ball was won, before the defence was set')
    if not reasons and 'between' in k:
        reasons.append('it attacked the gap in the line')
    return reasons[:2]


# ======================================================================================== the texts
def _cap(s):
    return s[:1].upper()+s[1:] if s else s


def _sentence(parts):
    parts = [p for p in parts if p]
    if not parts:
        return None
    s = parts[0] if len(parts) == 1 else ', '.join(parts[:-1])+' and '+parts[-1]
    return _cap(s)+'.'


def _space(p):
    """The receiver had space at the reception: nobody within SEPARATION_M of the ball there, nor a defender goal-side
    of the receiver within it (Bosnia 38:55: the ball 3.9 m from the nearest defender, the receiver's marker 2.4 m from him,
    goal-side: no space)."""
    if p['separationM'] is None or p['separationM'] < SEPARATION_M:
        return False
    return p.get('goalSideMarkerM') is None or p['goalSideMarkerM'] >= SEPARATION_M


def _where(seq, c):
    """Where the receiver got the ball, in words ('' when nothing can be said)."""
    p, sp = c['pass'], c['space']
    if p['beyondLine']:
        return 'behind the defence' if p.get('beyondInView') is not False else 'beyond the defenders in view'
    if sp is not None and sp['kind'] == 'between' and sp.get('inView') is not False:
        return 'in the gap between two defenders'
    if _space(p):
        return 'with space around them'
    return ''


def combination_title(c):
    p, r, t = c['pass'], c['run'], c['timing']
    k = r['kinds']
    if c['thirdMan']:
        return 'Third-man run'
    if p['kind'] == 'through' and 'between' in k:
        return 'Run between defenders and a through ball'
    if p['kind'] == 'through':
        return 'Run in behind and a through ball' if p['beyondLine'] else 'Run and a through ball'
    if 'overlap' in k:
        return 'Overlapping run and pass'
    if 'underlap' in k:
        return 'Underlapping run and pass'
    if ('transition' in k or c.get('runBeforeWin')) and t['verdict'] == 'in_stride':
        return 'Counter-attacking run and pass'
    return 'Well-timed run and pass' if t['verdict'] == 'in_stride' else 'Run and pass'


def combination_texts(seq, c):
    """{title, observed, why, better, pointer} of one combination for the scoring team, at the sequence's band: what
    happened in a sentence or two, why it worked in one, no measurements (they are in combination_details)."""
    band = seq.band
    p, r, t, d = c['pass'], c['run'], c['timing'], c['defending'] or {}
    m = _mentions(seq)
    rk, pk = r['key'], p['passer']
    partly = '' if p['releaseSeen'] else ' (the pass itself was partly out of sight)'
    where = _where(seq, c)
    if c['thirdMan']:
        tm = c['thirdMan']
        obs = (f"{m(tm['first'], start=True)} passed to {m(tm['link'])}, who found {m(rk, 'runner')} already running"
               f"{partly}. {m(rk, 'runner', start=True)} took it {where or 'on the move'}.")
    elif c.get('runBeforeWin'):
        obs = (f"{m(rk, 'runner', start=True)} was already running forward when {m(pk, 'passer')} won the ball and played it "
               f"straight into the run{partly}."
               + (f" {m(rk, 'runner', start=True)} took it {where}." if where else ''))
    else:
        verb = {'through': 'played the ball into the space ahead of them',
                'line_break': f"played it past {vc.count(len(p['bypassed']), 'defender')} "
                              + ('into their path' if p['delivery'] == 'path' else 'to them'),
                'between_lines': 'found them between the lines'}.get(p['kind'])
        if verb is None:
            verb = {'path': 'played it into their path', 'feet': 'passed it to their feet'}.get(p['delivery'], 'passed to them')
        # a cut-back or a cross into the box is said as one (PSG v Bayern 77:13: pulled back from the right of the box to
        # the runner arriving at the far side)
        shape = seq._pass_shape(p['event']) if hasattr(seq, '_pass_shape') else None
        if shape == 'cutback':
            verb = 'pulled the ball back across the box ' + ('into their path' if p['delivery'] == 'path' else 'to them')
        elif shape == 'cross':
            verb = 'crossed it into the box ' + ('into their path' if p['delivery'] == 'path' else 'to them')
        when = {'in_stride': ' as the run went on' if band != 'development' else ' while they were running',
                'run_early': ' after they had stopped', 'behind_runner': ', but behind the run',
                'to_feet': ' once they had stopped'}.get(t['verdict'], '')
        told = 'behind' in r['kinds'] and where in ('behind the defence', 'beyond the defenders in view')   # said once
        obs = (f"{m(rk, 'runner', start=True)} made {describe_run(seq, r, band)}, and {m(pk, 'passer')} {verb}{when}{partly}."
               + (f" {m(rk, 'runner', start=True)} took it {where}." if where and not told else ''))
    reasons = []
    runner = m(rk, 'runner')
    if c.get('runBeforeWin'):
        reasons.append({'development': 'the run had started before the ball was won, so the pass could go straight away',
                        'intermediate': 'the run had started before the ball was won, so the pass could go at once',
                        'advanced': 'the run started before the turnover, so the release came before the defence could reset'}[band])
    if p['momentum'] and t['verdict'] == 'in_stride':
        reasons.append({'development': f"{runner} got the ball running fast towards goal",
                        'intermediate': f"{runner} took it at full speed, faster than the nearest defender could get back",
                        'advanced': f"{runner} received it at full speed towards goal, with the nearest defender unable to match it"}[band])
    if t['verdict'] == 'in_stride' and len(reasons) < 2 and (p['delivery'] == 'path' or not p['momentum']):
        if p['delivery'] == 'path':
            reasons.append({'development': f"the ball went in front of {runner}, who could keep running onto it",
                            'intermediate': f"the pass went ahead of {runner}, who could take it without slowing down",
                            'advanced': 'it was released into the space ahead of the run, so the run kept its speed'}[band])
        else:
            reasons.append(f"{runner} took it on the run")
    if p['laneOpen'] and len(reasons) < 2:
        nar = d.get('narrowed')
        if nar and band != 'development':
            reasons.append(f"{m(nar['key'], 'defender')} was near the line of the pass but couldn't get there in time")
        else:
            reasons.append('nobody could get to the pass' if band == 'development' else 'no defender could reach the pass')
    if p['beyondLine'] and p.get('beyondInView') is not False and len(reasons) < 2:
        cov = d.get('cover') or {}
        if cov.get('key') is None and cov.get('inView'):
            reasons.append({'development': f"{runner} was behind the defenders with nobody behind them",
                            'intermediate': 'it arrived behind the defence with nobody covering',
                            'advanced': 'the ball broke the line before any cover could get across'}[band])
        else:
            reasons.append('it arrived behind the defence' if band != 'advanced' else 'the ball broke the back line')
    elif _space(p) and len(reasons) < 2:
        reasons.append(f"{runner} had space to take it")
    for x in why_run(seq, r, band, m):
        if len(reasons) >= 2:
            break
        if x not in reasons:
            reasons.append(x)
    better = None
    if t['verdict'] == 'run_early':
        better = (f"The run came early: {runner} had to stop and wait for the ball. Starting the run as the passer gets ready "
                  f"to play keeps its speed.")
    elif t['verdict'] == 'behind_runner':
        better = f"The ball arrived behind the run and {runner} had to turn back for it: the space ahead of the run was the target."
    pointer = ('third_man' if c['thirdMan'] else 'through_ball' if p['kind'] == 'through' else
               'overlap' if ('overlap' in r['kinds'] or 'underlap' in r['kinds']) else
               'transition_run' if ('transition' in r['kinds'] or c.get('runBeforeWin')) else 'run_pass')
    return {'title': combination_title(c), 'observed': obs, 'why': _sentence(reasons[:2]), 'better': better, 'pointer': pointer}


def defending_texts(seq, c):
    """The conceding team's side of one combination: {kind, title, category, observed, interpretation, alternative,
    pointer, players} or None when there is nothing measured to say. A run tracked and beaten by the pass is credited as
    reasonable defending, never called a mistake."""
    d = c['defending'] or {}
    v = d.get('verdict')
    r = c['run']
    m = _mentions(seq)
    mk = d.get('marker') or {}
    if v == 'beaten_good':
        who = m(mk['key'], 'defender', start=True)
        runner = m(r['key'], 'runner')
        extra = (f", and {m(d['narrowed']['key'], 'defender')} was near the line of the pass" if d.get('narrowed') else
                 f", with {m(d['cover']['key'], 'defender')} covering" if (d.get('cover') or {}).get('key') else '')
        return {'kind': 'run_tracked', 'title': 'Reasonable defending, beaten by the pass', 'category': 'SUCCESSFUL_TACTICAL_ACTION',
                'observed': f"{who} went with {runner} and stayed close until the ball arrived{extra}.",
                'interpretation': 'The run was tracked: the pass and the run beat it, not a defensive mistake.',
                'alternative': None, 'pointer': None, 'players': [mk['key']]}
    if v == 'not_tracked':
        who = m(mk['key'], 'defender', start=True)
        runner = m(r['key'], 'runner')
        return {'kind': 'run_not_tracked', 'title': 'Run not tracked', 'category': 'TACTICAL_ORGANIZATION_ERROR',
                'observed': f"{who} was {vc.near(mk['startM'])} {runner} when the run started but didn't go with it, and was "
                            f"well away by the time the ball arrived.",
                'interpretation': f"{_cap(runner)} got away from the nearest defender.",
                'alternative': 'Go with the run: stay goal-side and close, or pass the runner on to the defender behind.',
                'pointer': 'track_runner', 'players': [mk['key']]}
    if v == 'stepped_out':
        st = d['stepped']
        who = m(st['key'], 'defender', start=True)
        return {'kind': 'stepped_out', 'title': 'Space left behind a defender who stepped out', 'category': 'TACTICAL_ORGANIZATION_ERROR',
                'observed': f"{who} stepped out towards the ball just before the pass, and {m(r['key'], 'runner')} received it "
                            f"in the space behind.",
                'interpretation': 'Nobody filled the space that defender left.',
                'alternative': 'When one defender steps out, the next drops in behind to cover the space.',
                'pointer': 'line_step', 'players': [st['key']]}
    if v == 'no_cover':
        return {'kind': 'no_cover', 'title': 'No cover behind the line', 'category': 'TACTICAL_ORGANIZATION_ERROR',
                'observed': f"Nobody was covering behind the defence where {m(r['key'], 'runner')} received the ball, and that "
                            f"area was in the camera's view.",
                'interpretation': 'The space behind the defence was open when the pass came.',
                'alternative': 'Keep a covering defender behind the line on the side of the ball.',
                'pointer': 'cover', 'players': []}
    if mk.get('state') == 'outpaced':
        who = m(mk['key'], 'defender', start=True)
        return {'kind': 'run_outpaced', 'title': 'Run followed, outpaced', 'category': 'UNDETERMINED',
                'observed': f"{who} ran with {m(r['key'], 'runner')} but couldn't keep up.",
                'interpretation': 'Beaten for pace by the run, not left unmarked.', 'alternative': None, 'pointer': None,
                'players': [mk['key']]}
    return None


MOVE_TITLES = (('between', 'Run between defenders'), ('behind', 'Run in behind'), ('overlap', 'Overlapping run'),
               ('underlap', 'Underlapping run'), ('drew', 'Movement that drew a defender'), ('transition', 'Counter-attacking run'),
               ('option', 'Run that offered a forward pass'), ('separation', 'Run that created separation'),
               ('support', 'Supporting run'))


def move_texts(seq, r):
    """{title, observed, why, pointer} of a run no pass found (it can be good without the ball: never judged on that)."""
    band = seq.band
    k = r['kinds']
    m = _mentions(seq)
    title = next((t for key, t in MOVE_TITLES if key in k), 'Run into space')
    pace = vc.pace(r['speedMs']) if band != 'development' else ''
    obs = f"{m(r['key'], 'runner', start=True)} made {describe_run(seq, r, band)}{' '+pace if pace else ''} around {seq.clock(r['t0'])}."
    nxt = next((e for e in seq.ev if e['kind'] == 'pass' and e['team'] == seq.team and r['t0'] <= e['t'] <= r['t1']+2.0), None)
    if nxt is not None and nxt['receiver'] != r['key'] and 'drew' not in k:
        obs += f" The next pass went to {m(nxt['receiver'])}."
    pointer = ('drew_run' if 'drew' in k else 'overlap' if ('overlap' in k or 'underlap' in k) else
               'support_run' if ('support' in k or 'option' in k) else 'transition_run' if 'transition' in k else 'run')
    return {'title': title, 'observed': obs, 'why': _sentence(why_run(seq, r, band, m)), 'pointer': pointer}


def line_pass_texts(seq, p):
    """{title, observed, why, pointer} of a through ball or line-breaking pass no run was linked to."""
    band = seq.band
    m = _mentions(seq)
    title = {'through': 'Through ball', 'line_break': 'Line-breaking pass', 'between_lines': 'Pass between the lines'}[p['kind']]
    partly = '' if p['releaseSeen'] else ' (the pass itself was partly out of sight)'
    n = len(p['bypassed'])
    if p['kind'] == 'through':
        obs = (f"{m(p['passer'], 'passer', start=True)} played the ball past {vc.count(n, 'defender')} into the space ahead of "
               f"{m(p['receiver'])}, who ran on to it{partly}.")
    else:
        obs = f"{m(p['passer'], 'passer', start=True)} played the ball past {vc.count(n, 'defender')} to {m(p['receiver'])}{partly}."
    reasons = []
    if p['laneOpen']:
        reasons.append('no defender could reach it on the way' if band != 'development' else 'nobody could get to it')
    if p['beyondLine'] and p.get('beyondInView') is not False:
        reasons.append('it was received behind the defence')
    elif _space(p):
        reasons.append('it was received with space to turn' if p['kind'] != 'through' else 'it was received with space to run into')
    return {'title': title, 'observed': obs, 'why': _sentence(reasons),
            'pointer': 'through_ball' if p['kind'] == 'through' else 'line_break'}


def move_details(seq, r):
    """The measured details of a run no pass found (sentences no other section says)."""
    f = r['facts']
    top = f", top {r['topMs']:.0f} m/s" if r['topMs'] else ''
    out = [f"Measured: {r['metres']:.0f} m in {r['t1']-r['t0']:.1f} s{top}."]
    if f.get('marker') is not None and f.get('markerEndM') is not None:
        out.append(f"Defending: {seq.name(f['marker'])} started {f['markerStartM']:.0f} m from the runner and was "
                   f"{f['markerEndM']:.0f} m away at its end.")
    if 'behind' in r['kinds'] and f.get('behindInView') is False:
        out.append("Part of the space behind was out of the camera's view: a defender may have been there.")
    out.append('Evidence: run observed (the runner placed on the pitch through it); no pass to the runner was linked to it.')
    return out


def _pass_line(p):
    nr, nb = len(p['laneReach']), len(p['bypassed'])
    lane = "nobody could reach the ball's line" if p['laneOpen'] else f"{nr} defender{'s' if nr != 1 else ''} could have reached the ball's line"
    past = 'past no defender' if nb == 0 else f"past {nb} defender{'s' if nb != 1 else ''}"
    press = f"; played with a defender {p['passerPressedM']:.0f} m from the passer" if p.get('underPressure') else ''
    return f"Pass: {p['metres'] or 0:.0f} m, {p['forwardM']:.0f} m towards goal, {past}; {lane}{press}."


def line_pass_details(seq, p):
    """The measured details of a line-breaking pass (sentences no other section says)."""
    words = {'observed': 'observed', 'inferred': 'inferred', 'ambiguous': 'uncertain'}
    return [_pass_line(p),
            f"Evidence: pass {words.get(p['tier'], p['tier'])}; passer "
            + ('observed (seen with the ball).' if p['releaseSeen'] else "inferred (the ball's flight traced back to them).")]


def combination_details(seq, c):
    """The measured details of one combination for the report (timing, space, the pass, the defenders, the evidence):
    sentences no other section says."""
    p, r, t, sp, d, ev = c['pass'], c['run'], c['timing'], c['space'], c['defending'] or {}, c['evidence']
    runner = seq.name(r['key'])
    out = []
    if t['verdict'] == 'in_stride':
        out.append(f"Timing: the ball was played {max(0.0, t['leadS']):.1f} s into the run with {runner} at "
                   f"{t['speedAtRelease'] or 0:.0f} m/s, still {t['speedAtReception'] or 0:.0f} m/s when it arrived.")
    elif t['verdict'] == 'run_early':
        out.append(f"Timing: {runner} had stopped {t['waitedS']:.1f} s before the ball was played: the run came early.")
    elif t['verdict'] == 'behind_runner':
        out.append(f"Timing: the ball arrived {abs(p.get('aheadM') or 0):.0f} m behind where {runner} was running.")
    elif t['verdict'] == 'to_feet':
        out.append(f"Timing: {runner} had stopped and took the pass to feet.")
    else:
        out.append('Timing: not clear enough from the tracking to call early, late or in stride.')
    view_words = {True: ', all of it in view.', False: '; part of it was out of view, so a defender may have been there.'}
    if sp is None:
        out.append('Space: no gap in the line or space behind it measured at the release.')
    elif sp['kind'] == 'between':
        a, b = sp['defenders']
        out.append(f"Space: the {sp['gapM']:.0f} m gap between {seq.name(a)} and {seq.name(b)} at the release"
                   + view_words.get(sp.get('inView'), '.'))
    else:
        out.append(f"Space: behind the defensive line ({len(p['lineKeys'])} defenders in it at the release)"
                   + view_words.get(sp.get('inView'), '.'))
    out.append(_pass_line(p))
    mk = d.get('marker') or {}
    if mk.get('key') is not None and mk.get('receptionM') is not None:
        state = {'tracked': ' (went with the run)', 'lost': ' (did not go with the run)', 'outpaced': ' (ran with it and was outpaced)',
                 'to_ball': ' (went towards the ball instead)'}.get(mk.get('state'), '')
        out.append(f"Defending: {seq.name(mk['key'])} started {mk['startM']:.0f} m from {runner} and was {mk['receptionM']:.0f} m "
                   f"away at the reception{state}.")
    cov = d.get('cover') or {}
    if cov.get('key') is not None:
        out.append(f"Cover: {seq.name(cov['key'])} was goal-side, {cov['metres']:.0f} m from the reception.")
    elif cov.get('inView'):
        out.append('Cover: nobody goal-side near the reception (that area was in view).')
    out.append(f"Evidence: run {ev['run']}; pass {ev['pass']}; passer {ev['passer']}; space {ev['space']}; timing {ev['timing']}; "
               f"defending {ev['defending']}.")
    return out
