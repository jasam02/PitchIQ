"""Player analytics from a finished result: heatmaps, average positions and movement trails, computed from the
finalized global identities and their observed pitch positions. Nothing here runs a model or reads the video.

Pipeline: result.json -> extract(): per identity (the final roster: team players and goalkeepers with a confirmed
slot, so corrections, exclusions and relabelling apply) the OBSERVED samples with a valid, trusted pitch position,
each carrying the seconds of video it stands for -> select a player and a time range -> heatmap(), average(),
averages(), trail(), coverage() -> JSON the page renders on the same pitch as the 2D match view.

Conventions, shared with tactical.js: positions are normalized pitch coordinates of the feet, x 0..1 from the left
goal line to the right goal line, y 0..1 from the far touchline to the near touchline, on a 105 x 68 m pitch;
observed samples are smoothed with the same centred 0.14 s window the 2D view uses, so the trail runs through the
same points the board shows. Time is video time: a sample stands for half the distance to its neighbours on each
side, never more than SAMPLE_CAP/2 seconds a side, so denser sampling never means more occupancy and a long absence
is never counted as standing still at the last known place. Coverage is the union of the seconds the samples stand
for over the selected interval, not a frame count.

Excluded, never clamped onto the pitch: positions off the pitch (beyond OUTSIDE), a registration below
MIN_PITCH_CONFIDENCE (the pitch model's own MEDIUM level: LOW is out), a person whose box is cut by the frame edge (the
feet unseen), an identity below MIN_IDENTITY_CONFIDENCE or not confirmed on that frame, anyone who is not a confirmed
team player or goalkeeper of the final roster (referees, staff, excluded, retired, unconfirmed A-? identities), and
every estimate (the timeline's interpolated and predicted positions are not observations). The positions are the raw
observations: the 2D view's stabilized stream (soccer/trajectory.py) is not used here.

How certain the counted positions are is reported, not hidden: quality() gives, for a selection, the shares of its
observed time whose registration the pitch model rates HIGH and MEDIUM, and the page says so when MEDIUM dominates.

The heatmap the page draws colours only the busiest cells holding HEAT_AREA of the observed time (busiest_cells()):
where the player played, not everywhere he passed. Over a full match (fullmatch/analytics.MatchSamples) a selection
that runs over both halves also gets a heatmap, coverage, average position and zones per half, the average positions
of the players the average tab draws per half and, when asked for, a movement trail per half (report()'s `halves`),
and the match's positions can be laid out with each team attacking the same way in both halves (`frame` 'attack').
"""
import math
from bisect import bisect_left, bisect_right

import numpy as np

from . import pitch_model

LENGTH, WIDTH = 105.0, 68.0          # metres; the registration's size is used when the result carries one
OUTSIDE = .02                        # normalized: a position this far beyond a line is still the pitch (a foot on the touchline)
# A sample's pitch confidence is the frame registration's confidence times its local projection certainty
# (registration.position). A position counts when that is at the pitch model's MEDIUM level or better
# (soccer/pitch_model.py: HIGH >= .7, MEDIUM >= .35, LOW below): the analytics trust what the system itself rates
# MEDIUM or HIGH, as the playable region already does (the pitch model drives it at MEDIUM or better). LOW stays out.
# Until 2026-10-18 the floor was 0.5, above MEDIUM, and runs without keyframes are capped at MEDIUM by design (an
# automatic midfield anchor without an independent painted line; pitch_model._lifts_cap): on the user's amateur run
# (auto-midfield anchor, no keyframes) no observation reached 0.5 (pitch confidence p10/p50/p90 .36/.39/.40), on the
# Veo run 16% did, and the Analytics view was empty while the 2D view drew the players. On the broadcast run 2.4% of
# the observations lie between .35 and .5. Because MEDIUM positions are less certain, every report says how much of
# its observed time rests on a HIGH and on a MEDIUM registration (quality()), and the page says when MEDIUM dominates.
MIN_PITCH_CONFIDENCE = pitch_model.MEDIUM
HIGH_PITCH_CONFIDENCE = pitch_model.HIGH   # observed time at or above this is reported as HIGH, from MEDIUM up to it as MEDIUM
MOSTLY_MEDIUM = .5                   # more than this share of the observed time on a MEDIUM registration: the page says the
                                     # positions are less certain (a measured share; no number of metres is claimed)
MIN_IDENTITY_CONFIDENCE = .3
SMOOTH_WINDOW = .14                  # s: the 2D view's centred window over observed samples
SAMPLE_CAP = .5                      # s: a gap between consecutive samples up to this is covered (half to each); of a longer gap, a
                                     # sample stands for only SAMPLE_CAP/2: the rest is unseen time, not occupancy
HEAT_CELL = 1.0                      # m: heatmap grid cell
# m: Gaussian smoothing of the occupancy grid. 2.5 m until 2026-11-24, when over a half (45 min) the map broke into
# islands a few metres wide. A rule-of-thumb bandwidth (Silverman's, for two dimensions) for a half's positions, a few
# hundred independent ones spread about 12 m, is 4-5 m, and larger for a few minutes of them, so 4 m is not too smooth
# for a short range by the same rule.
HEAT_SIGMA = 4.0
# The share of the observed time the drawn map colours: the smallest set of cells holding it (the busiest cells first);
# the rest of the time, spread thinly over the rest of the pitch, is left clear. On the two full matches of 2026-11-23
# the drawing before (every cell from about 1.5% of the busiest one coloured) painted a median 81-84% of the pitch for
# an outfield player over a whole match, and 65-75% over a half: the map showed everywhere the player had ever been, not
# where he played. The cells holding 80% of a half's time (at HEAT_SIGMA) cover a median 34-35% of the pitch, of which
# 25-26% is clearly coloured (the ramp fades in from the area's edge).
HEAT_AREA = .8
HEAT_CORE = .5                       # the core: the busiest cells holding half of the observed time
THIRDS = ('own', 'middle', 'final')  # zones(): the thirds of the pitch length from the team's own goal line
CHANNELS = ('left', 'centre', 'right')   # and of its width, as the team attacks
TRAIL_GAP = 1.0                      # s: consecutive samples further apart than this are not joined (the 2D view's interpolateGap)
TRAIL_MAX_SPEED = 12.0               # m/s: a faster step between consecutive samples, over at least JUMP_MIN metres, is a registration
JUMP_MIN = 2.0                       # m: glitch, not a run (a far player's position jitters by half a metre a frame: that is not a jump)
LOW_COVERAGE = .5                    # coverage below this is flagged
CURRENT_WINDOW = 300.0               # s: "current 5 minutes" is the five-minute block the playhead is in


class Samples:
    """The observed samples of every analysable identity of a result."""

    def __init__(self, result, min_pitch_confidence=MIN_PITCH_CONFIDENCE, min_identity_confidence=MIN_IDENTITY_CONFIDENCE):
        frames = result.get('frames') or []
        video = result.get('video') or {}
        size = ((result.get('tactical') or {}).get('pitchSize') or {})
        self.length = float(size.get('length') or LENGTH)
        self.width = float(size.get('width') or WIDTH)
        self.fps = float(video.get('fps') or 0.0) or 25.0
        self.cap = max(SAMPLE_CAP, 2.5/self.fps)
        self.start = frames[0]['time'] if frames else 0.0
        self.end = frames[-1]['time'] if frames else 0.0
        self.people = roster(result)
        self.min_pitch_confidence = min_pitch_confidence
        self.excluded = {'offPitch': 0, 'lowPitchConfidence': 0, 'clipped': 0, 'lowIdentityConfidence': 0, 'notConfirmed': 0, 'notInRoster': 0}
        raw = {pid: ([], [], [], [], [], []) for pid in self.people}   # t, x, y, identity confidence, pitch confidence, sigma (m)
        for f in frames:
            t = float(f['time'])
            seen = set()
            for p in f.get('people') or []:
                pid = p.get('id')
                if not pid:
                    continue
                if pid not in raw:
                    self.excluded['notInRoster'] += 1
                    continue
                if p.get('state') != 'confirmed':
                    self.excluded['notConfirmed'] += 1
                    continue
                if (p.get('identityConfidence') or 0.0) < min_identity_confidence:
                    self.excluded['lowIdentityConfidence'] += 1
                    continue
                pos = p.get('pitch')
                if not _valid(pos):
                    self.excluded['offPitch'] += 1
                    continue
                if (p.get('pitchConfidence') or 0.0) < min_pitch_confidence:
                    self.excluded['lowPitchConfidence'] += 1
                    continue
                if p.get('pitchClipped'):
                    self.excluded['clipped'] += 1
                    continue
                if pid in seen:
                    continue   # one identity, one position per frame
                seen.add(pid)
                ts, xs, ys, cs, qs, ss = raw[pid]
                ts.append(t)
                xs.append(float(pos[0]))
                ys.append(float(pos[1]))
                cs.append(float(p.get('identityConfidence') or 0.0))
                qs.append(float(p.get('pitchConfidence') or 0.0))
                sigma = p.get('pitchSigma')
                ss.append(float(max(sigma)) if isinstance(sigma, (list, tuple)) and sigma and all(isinstance(v, (int, float)) for v in sigma) else math.nan)
        self.tracks = {}
        for pid, (ts, xs, ys, cs, qs, ss) in raw.items():
            if not ts:
                continue
            t = np.array(ts, np.float64)
            order = np.argsort(t, kind='stable')
            t, x, y = t[order], np.array(xs, np.float64)[order], np.array(ys, np.float64)[order]
            c, q, sg = np.array(cs, np.float64)[order], np.array(qs, np.float64)[order], np.array(ss, np.float64)[order]
            # Runs of continuous observation: a break where the samples are further apart than TRAIL_GAP or where the
            # step is faster than any player (a registration glitch). Smoothing never bleeds across a break.
            why = _breaks(t, x, y, self.length, self.width)
            run = np.cumsum(why != '')
            sx, sy = x.copy(), y.copy()
            for k in np.unique(run):
                m = run == k
                sx[m], sy[m] = _smooth(t[m], x[m], y[m], SMOOTH_WINDOW)
            # The raw (unsmoothed) positions and the per-sample confidences are kept for analyses built on these samples
            # (soccer/team_shape.py): identity confidence, pitch confidence and the position sigma in metres.
            self.tracks[pid] = {'t': t, 'x': sx, 'y': sy, 'w': _weights(t, self.cap, 1/self.fps), 'run': run, 'why': why,
                                'rawX': x, 'rawY': y, 'identity': c, 'quality': q, 'sigma': sg}

    def window(self, pid, t0, t1):
        """The samples of an identity within [t0, t1]: (t, x, y, w, run, why) arrays, empty when none."""
        tr = self.tracks.get(pid)
        if tr is None:
            return tuple(np.zeros(0) for _ in range(4))+(np.zeros(0, int), np.zeros(0, dtype=object))
        a, b = bisect_left(tr['t'].tolist(), t0), bisect_right(tr['t'].tolist(), t1)
        return tr['t'][a:b], tr['x'][a:b], tr['y'][a:b], tr['w'][a:b], tr['run'][a:b], tr['why'][a:b]


def _breaks(t, x, y, length, width, gap=TRAIL_GAP, max_speed=TRAIL_MAX_SPEED, jump_min=JUMP_MIN):
    """Per sample, why a break precedes it ('' when none): 'unseen' when the previous sample is more than `gap` seconds
    earlier, 'jump' when the step from it is faster than `max_speed` over at least `jump_min` metres."""
    why = np.full(len(t), '', dtype=object)
    if len(t) > 1:
        dt = np.diff(t)
        metres = np.hypot(np.diff(x)*length, np.diff(y)*width)
        speed = np.divide(metres, dt, out=np.zeros_like(metres), where=dt > 0)
        why[1:][dt > gap] = 'unseen'
        why[1:][(dt <= gap) & (speed > max_speed) & (metres >= jump_min)] = 'jump'
    return why


def roster(result):
    """{id: {'id', 'display', 'team', 'role'}} of the identities the analytics describe: the final roster's team players
    and goalkeepers of team A or B with a confirmed slot. Everything else (referees, excluded, retired, unconfirmed
    A-? identities) is left out, so corrections apply."""
    match = result.get('match') or {}
    out = {}
    for key, role in (('players', 'PLAYER'), ('goalkeepers', 'GOALKEEPER')):
        for e in match.get(key) or []:
            pid = e.get('id')
            if not pid or e.get('team') not in ('A', 'B') or e.get('confirmed') is False:
                continue
            out[pid] = {'id': pid, 'display': e.get('display') or pid, 'team': e['team'], 'role': role}
    return out


def _valid(p):
    return isinstance(p, (list, tuple)) and len(p) == 2 and all(isinstance(v, (int, float)) and math.isfinite(v) for v in p) \
        and -OUTSIDE <= p[0] <= 1+OUTSIDE and -OUTSIDE <= p[1] <= 1+OUTSIDE


def _smooth(t, x, y, window):
    """The 2D view's smoothing: every sample becomes the mean of the samples within +-window/2 of it."""
    if len(t) < 2:
        return x, y
    lo = np.searchsorted(t, t-window/2, side='left')
    hi = np.searchsorted(t, t+window/2, side='right')
    cx, cy = np.concatenate([[0.0], np.cumsum(x)]), np.concatenate([[0.0], np.cumsum(y)])
    n = hi-lo
    return (cx[hi]-cx[lo])/n, (cy[hi]-cy[lo])/n


def _weights(t, cap, step):
    """Seconds each sample stands for: half the distance to each neighbour, at most cap/2 a side, and half a frame step
    on an open side (before the first sample, after the last). Weights of consecutive samples never overlap, so their
    sum is the covered time, whatever the sampling rate."""
    n = len(t)
    if n == 0:
        return np.zeros(0)
    w = np.zeros(n)
    if n > 1:
        half = np.minimum(np.diff(t), cap)/2
        w[:-1] += half
        w[1:] += half
    w[0] += step/2
    w[-1] += step/2
    return w


def coverage(samples, pid, t0, t1):
    """Observed seconds (the union of what the samples stand for, clipped to the interval), the interval, its share,
    and the sample count."""
    t, x, y, w, _, _ = samples.window(pid, t0, t1)
    interval = max(0.0, t1-t0)
    seconds = float(min(w.sum(), interval)) if len(w) else 0.0
    share = seconds/interval if interval > 0 else 0.0
    return {'observedSeconds': round(seconds, 2), 'intervalSeconds': round(interval, 2), 'coverage': round(min(1.0, share), 3),
            'samples': int(len(t)), 'low': bool(len(t)) and share < LOW_COVERAGE}


def level_seconds(q, w):
    """(HIGH, MEDIUM, LOW) seconds of samples with pitch confidences q standing for w seconds each, at the pitch model's
    levels (HIGH_PITCH_CONFIDENCE and pitch_model.MEDIUM). LOW time exists only where a caller lowered the floor."""
    q, w = np.asarray(q, np.float64), np.asarray(w, np.float64)
    high = q >= HIGH_PITCH_CONFIDENCE
    medium = (q >= pitch_model.MEDIUM) & ~high
    return float(w[high].sum()), float(w[medium].sum()), float(w[~high & ~medium].sum())


def quality_of(high, medium, low):
    """The registration quality of a selection from its (HIGH, MEDIUM, LOW) seconds: the seconds and the shares of its
    observed time, the level holding most of it (None without any), and `mostlyMedium` when MEDIUM holds more than
    MOSTLY_MEDIUM of it (the page then says the registration places those positions with only medium confidence)."""
    total = high+medium+low
    share = lambda v: round(v/total, 3) if total > 0 else 0.0
    seconds = {'HIGH': high, 'MEDIUM': medium, 'LOW': low}
    return {'seconds': round(total, 2), 'highSeconds': round(high, 2), 'mediumSeconds': round(medium, 2), 'lowSeconds': round(low, 2),
            'high': share(high), 'medium': share(medium), 'low': share(low),
            'level': max(seconds, key=seconds.get) if total > 0 else None, 'mostlyMedium': bool(total > 0 and medium/total > MOSTLY_MEDIUM)}


def _level_seconds_of(samples, pid, t0, t1):
    tr = samples.tracks.get(pid)
    if tr is None:
        return 0.0, 0.0, 0.0
    a, b = int(np.searchsorted(tr['t'], t0, side='left')), int(np.searchsorted(tr['t'], t1, side='right'))   # as window()
    return level_seconds(tr['quality'][a:b], tr['w'][a:b])


def quality(samples, pid, t0, t1):
    """How certain the registration behind a player's positions in [t0, t1] is: of the observed time (each sample's
    seconds, as for the coverage) the shares whose pitch confidence the pitch model rates HIGH and MEDIUM (quality_of).
    Measured shares only: nothing says by how many metres a MEDIUM position may be off."""
    return quality_of(*_level_seconds_of(samples, pid, t0, t1))


def pooled_quality(samples, pids, t0, t1):
    """quality() over several players together (their observed seconds added): what the average tab draws."""
    parts = [_level_seconds_of(samples, pid, t0, t1) for pid in pids]
    return quality_of(*(sum(p[k] for p in parts) for k in range(3)))


def heatmap(samples, pid, t0, t1, cell=HEAT_CELL, sigma=HEAT_SIGMA):
    """Observed time per cell of a metres grid over the pitch, Gaussian-smoothed (seconds per cell; the total stays the
    observed time). {'cols', 'rows', 'cell', 'sigma', 'max', 'seconds', 'grid' (rows of cols, far touchline first),
    'area' (the cells the page colours: busiest_cells(HEAT_AREA)), 'core' (busiest_cells(HEAT_CORE))}."""
    t, x, y, w, _, _ = samples.window(pid, t0, t1)
    cols, rows = int(math.ceil(samples.length/cell)), int(math.ceil(samples.width/cell))
    grid = np.zeros((rows, cols))
    if len(t):
        cx = np.clip((x*samples.length/cell).astype(int), 0, cols-1)   # samples are already on the pitch (OUTSIDE at most)
        cy = np.clip((y*samples.width/cell).astype(int), 0, rows-1)
        np.add.at(grid, (cy, cx), w)
        grid = _blur(grid, sigma/cell)
    return {'cols': cols, 'rows': rows, 'cell': cell, 'sigma': sigma, 'max': round(float(grid.max()), 4) if len(t) else 0.0,
            'seconds': round(float(w.sum()), 2), 'grid': [[round(float(v), 4) for v in row] for row in grid],
            'area': busiest_cells(grid, HEAT_AREA, cell, samples), 'core': busiest_cells(grid, HEAT_CORE, cell, samples)}


def busiest_cells(grid, share, cell=HEAT_CELL, samples=None):
    """The smallest set of cells holding `share` of a heatmap grid's time (the busiest first): {'share', 'level' (the
    seconds of the quietest cell among them: the cells at or above it are the set), 'm2' (their area), 'pitchShare'
    (that area over the pitch's)}. Level and area 0 on an empty grid."""
    v = np.sort(np.asarray(grid, np.float64).ravel())[::-1]
    total = float(v.sum())
    pitch = (samples.length*samples.width) if samples is not None else LENGTH*WIDTH
    if total <= 0:
        return {'share': share, 'level': 0.0, 'm2': 0.0, 'pitchShare': 0.0}
    k = min(int(np.searchsorted(np.cumsum(v), share*total)), len(v)-1)   # cells 0..k hold at least `share` of the time
    m2 = (k+1)*cell*cell
    return {'share': share, 'level': round(float(v[k]), 4), 'm2': round(m2, 1), 'pitchShare': round(min(1.0, m2/pitch), 3)}


def _whole(parts):
    """Shares (summing to 1) as whole percentages summing to 100 (largest remainder)."""
    raw = [100.0*p for p in parts]
    out = [int(math.floor(r)) for r in raw]
    for k in sorted(range(len(raw)), key=lambda k: raw[k]-out[k], reverse=True)[:max(0, 100-sum(out))]:
        out[k] += 1
    return out


def zones(samples, pid, t0, t1):
    """Where the observed time was, in the team's attacking frame (samples.orient == 'attack': x 0 at the team's own goal
    line, y 0 on its left as it attacks): the shares of it in the thirds of the pitch length (THIRDS) and of its width
    (CHANNELS), as whole percentages summing to 100; None in the camera's frame (which end a team attacks is not
    known there) or without samples."""
    if getattr(samples, 'orient', None) != 'attack':
        return None
    t, x, y, w, _, _ = samples.window(pid, t0, t1)
    total = float(w.sum()) if len(t) else 0.0
    if total <= 0:
        return None
    third = np.clip((np.asarray(x)*3).astype(int), 0, 2)
    channel = np.clip((np.asarray(y)*3).astype(int), 0, 2)
    of = lambda k, which: float(w[which == k].sum())/total
    return {'thirds': dict(zip(THIRDS, _whole([of(k, third) for k in range(3)]))),
            'channels': dict(zip(CHANNELS, _whole([of(k, channel) for k in range(3)]))), 'seconds': round(total, 2)}


def _blur(grid, sigma_cells):
    if sigma_cells <= 0:
        return grid
    r = int(math.ceil(3*sigma_cells))
    k = np.exp(-.5*(np.arange(-r, r+1)/sigma_cells)**2)
    k /= k.sum()
    out = np.apply_along_axis(lambda v: np.convolve(v, k, mode='same'), 1, grid)
    out = np.apply_along_axis(lambda v: np.convolve(v, k, mode='same'), 0, out)
    total, kept = grid.sum(), out.sum()
    return out*(total/kept) if kept > 0 else out   # what the kernel pushed past the edges comes back: the total is the observed time


def average(samples, pid, t0, t1):
    """The time-weighted mean of the observed positions in the interval, with its coverage and registration quality;
    None when there is none."""
    t, x, y, w, _, _ = samples.window(pid, t0, t1)
    cov = coverage(samples, pid, t0, t1)
    info = samples.people.get(pid) or {'id': pid, 'display': pid, 'team': None, 'role': 'PLAYER'}
    if not len(t) or w.sum() <= 0:
        return dict(info, position=None, quality=quality(samples, pid, t0, t1), **cov)
    return dict(info, position=[round(float((x*w).sum()/w.sum()), 4), round(float((y*w).sum()/w.sum()), 4)],
                quality=quality(samples, pid, t0, t1), **cov)


def averages(samples, t0, t1, teams=('A', 'B')):
    """Average positions of every analysable identity of the given teams in the interval (those with samples)."""
    out = []
    for pid, info in samples.people.items():
        if info['team'] not in teams:
            continue
        a = average(samples, pid, t0, t1)
        if a['position'] is not None:
            out.append(a)
    out.sort(key=lambda a: (a['team'], a['role'] != 'PLAYER', a['display']))
    return out


def trail(samples, pid, t0, t1):
    """The observed path in the interval as segments of consecutive samples joined only across gaps of at most TRAIL_GAP
    seconds and steps slower than TRAIL_MAX_SPEED; the start and end samples; the breaks (with their seconds)."""
    t, x, y, w, run, why = samples.window(pid, t0, t1)
    segments, breaks = [], []
    if len(t):
        cut = [0]
        for i in range(1, len(t)):
            if run[i] != run[i-1]:
                cut.append(i)
                breaks.append({'from': round(float(t[i-1]), 3), 'to': round(float(t[i]), 3), 'seconds': round(float(t[i]-t[i-1]), 2), 'why': str(why[i])})
        cut.append(len(t))
        for a, b in zip(cut[:-1], cut[1:]):
            segments.append({'t': [round(float(v), 3) for v in t[a:b]], 'x': [round(float(v), 4) for v in x[a:b]], 'y': [round(float(v), 4) for v in y[a:b]]})
    point = lambda i: {'t': round(float(t[i]), 3), 'x': round(float(x[i]), 4), 'y': round(float(y[i]), 4)}
    return {'segments': segments, 'start': point(0) if len(t) else None, 'end': point(len(t)-1) if len(t) else None,
            'breaks': breaks, 'unseenSeconds': round(float(sum(b['seconds'] for b in breaks)), 2),
            'metres': round(float(sum(_length(s, samples) for s in segments)), 1)}


def _length(segment, samples):
    xs, ys = np.array(segment['x'])*samples.length, np.array(segment['y'])*samples.width
    return float(np.hypot(np.diff(xs), np.diff(ys)).sum()) if len(xs) > 1 else 0.0


def clamp_range(samples, t0=None, t1=None):
    """The requested interval clipped to the processed segment; the whole segment when not given."""
    clip = lambda v: min(samples.end, max(samples.start, float(v)))
    a = samples.start if t0 is None else clip(t0)
    b = samples.end if t1 is None else clip(t1)
    return (a, b) if b >= a else (a, a)


def current_block(samples, at, window=CURRENT_WINDOW):
    """The five-minute block of the segment that contains the playhead."""
    k = math.floor(max(0.0, float(at))/window)
    return clamp_range(samples, k*window, (k+1)*window)


def halves_within(parts, t0, t1):
    """The match's halves (parts: [{'half', 'label', 't0', 't1', ...}]) cut to [t0, t1]: those the range overlaps."""
    out = []
    for p in parts or ():
        a, b = max(float(p['t0']), t0), min(float(p['t1']), t1)
        if b > a:
            out.append(dict(p, t0=round(a, 3), t1=round(b, 3)))
    return out


def drawn_averages(samples, own, t0, t1, teams=(), right=None):
    """The average positions the average tab draws over [t0, t1]: every analysable identity of `teams`, or without
    teams the player's own (`own`, his average()) alone; and the registration quality of their pooled observed time.
    right: in the attacking frame the team drawn attacking toward x = 1; the positions of the other team (each team's
    are in its own attacking frame) are turned round so that the two teams face each other. None: as they are."""
    out = averages(samples, t0, t1, teams) if teams else ([own] if own is not None and own['position'] else [])
    q = pooled_quality(samples, [a['id'] for a in out], t0, t1)
    if right is not None:
        out = [dict(a, position=[round(1-a['position'][0], 4), round(1-a['position'][1], 4)]) if a['team'] != right else a
               for a in out]
    return out, q


def half_report(samples, pid, part, teams=(), right=None, with_trail=False):
    """One half of a selection (report()'s `halves`): the player's coverage, heatmap, average position and zones, the
    average positions the average tab draws on the half's map (drawn_averages over the half: `averages`, laid out as
    report()'s, and their `averagesQuality`), and with_trail the half's movement trail (`trail`)."""
    a, b = part['t0'], part['t1']
    own = average(samples, pid, a, b)
    drawn, q = drawn_averages(samples, own, a, b, teams, right)
    out = dict(part, coverage=coverage(samples, pid, a, b), heatmap=heatmap(samples, pid, a, b),
               average=own['position'], zones=zones(samples, pid, a, b), averages=drawn, averagesQuality=q)
    if with_trail:
        out['trail'] = trail(samples, pid, a, b)
    return out


SIDE_MARGIN = 5.0                    # m: an average this far from the pitch's long axis is on a side (left or right)


def halftime_change(samples, first, second):
    """How the player's average position moved from the first half to the second, in the attacking frame (None in the
    camera's frame or without both averages): `forward` metres toward the opponent's goal (negative: deeper), `wider`
    metres further from the pitch's long axis (negative: more central), the `sides` of the two averages ('left',
    'right' or 'centre' within SIDE_MARGIN of the axis, as the team attacks). A move of the averages of the observed
    positions: with a low coverage it can be the camera's view as much as the player."""
    if getattr(samples, 'orient', None) != 'attack' or not first.get('average') or not second.get('average'):
        return None
    (x1, y1), (x2, y2) = first['average'], second['average']
    side = lambda y: 'centre' if abs(y-.5)*samples.width < SIDE_MARGIN else ('left' if y < .5 else 'right')
    return {'forward': round((x2-x1)*samples.length, 1), 'wider': round((abs(y2-.5)-abs(y1-.5))*samples.width, 1),
            'sides': [side(y1), side(y2)],
            'low': bool(first['coverage']['low'] or second['coverage']['low'])}


def report(samples, pid, t0, t1, scope='selected', parts=None, trails=None):
    """Everything the page needs for one selection: coverage, heatmap, average (plus the scope's averages) and trail of
    the player, over [t0, t1]; the registration quality of the player's observed time (`quality`) and of the players
    the average tab draws together (`averagesQuality`).

    parts: the halves of a full match ([{'half', 'label', 't0', 't1', 'ends'}], fullmatch/analytics.halves); when the
    range runs over both, `halves` holds one half_report each (each tab draws a map per half).

    `frame` says how the positions are laid out: 'pitch' as the camera sees the pitch (the board's goal ends), or
    'attack' (fullmatch/analytics.MatchSamples with orient='attack': each team attacking toward x = 1 in every period,
    `attacksRight` the player's team). In that frame the averages of both teams are drawn with team A attacking toward
    x = 1, so team B's are turned back (`averagesFrame`).

    trails: whether the answer carries the movement trail, laid out as the rest (a whole match's is megabytes: the
    page's trail tab asks for it, the other tabs do not); None: only in the camera's frame (a segment's answer, which
    serves every tab). Over both halves each half carries its own (`halves[].trail`) and the whole range's is None."""
    teams = {'selected': (), 'A': ('A',), 'B': ('B',), 'both': ('A', 'B')}.get(scope, ())
    info = samples.people.get(pid)
    attack = getattr(samples, 'orient', None) == 'attack'
    with_trail = (not attack) if trails is None else bool(trails)
    right = ('A' if teams == ('A', 'B') else teams[0] if teams else info['team'] if info else None) if attack else None
    own = None
    out = {'player': info, 'range': {'t0': round(t0, 3), 't1': round(t1, 3), 'segment': [round(samples.start, 3), round(samples.end, 3)]},
           'rules': {'minPitchConfidence': samples.min_pitch_confidence, 'minIdentityConfidence': MIN_IDENTITY_CONFIDENCE, 'sampleCap': samples.cap,
                     'trailGap': TRAIL_GAP, 'trailMaxSpeed': TRAIL_MAX_SPEED, 'heatSigma': HEAT_SIGMA, 'heatArea': HEAT_AREA, 'heatCore': HEAT_CORE,
                     'lowCoverage': LOW_COVERAGE, 'smoothWindow': SMOOTH_WINDOW,
                     'highPitchConfidence': HIGH_PITCH_CONFIDENCE, 'mostlyMediumShare': MOSTLY_MEDIUM},
           'excluded': samples.excluded, 'pitch': {'length': samples.length, 'width': samples.width},
           'frame': {'kind': 'attack' if attack else 'pitch', 'attacksRight': info['team'] if attack and info else None}}
    if info is not None:
        out['coverage'] = coverage(samples, pid, t0, t1)
        out['heatmap'] = heatmap(samples, pid, t0, t1)
        out['average'] = own = average(samples, pid, t0, t1)
        halves = halves_within(parts, t0, t1)
        split = len(halves) > 1
        out['trail'] = trail(samples, pid, t0, t1) if with_trail and not split else None
        out['quality'] = quality(samples, pid, t0, t1)
        out['zones'] = zones(samples, pid, t0, t1)
        if split:
            out['halves'] = [half_report(samples, pid, h, teams, right, with_trail) for h in halves]
            out['halftimeChange'] = halftime_change(samples, out['halves'][0], out['halves'][1])
    out['averages'], out['averagesQuality'] = drawn_averages(samples, own, t0, t1, teams, right)
    out['averagesFrame'] = {'kind': 'attack' if attack else 'pitch', 'attacksRight': right}
    return out
