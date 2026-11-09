"""The ball's path from BallNet's per-frame peaks (soccer/ballnet.py), decoded offline over a whole segment.

The problem it solves: the old path decoder had to choose among detector candidates most of which were not the ball
(on the Veo match the real ball was among them on 22% of visible frames), so whenever the ball was hidden the path
glided to a sock, a line mark or a speck of the turf and snapped back when the ball reappeared. BallNet's peaks are
mostly the ball (precision ~85-96% at .5 on held-out footage), so the decoder can be simple and honest:

  - every frame is a layer: BallNet's peaks above NODE_FLOOR, plus "not on the path" (MISS);
  - a peak costs -logit(p) - VISIBLE_PRIOR (sure peaks are cheap, doubtful ones dear), MISS costs nothing;
  - a link from a peak at frame h to a peak at frame i (h < i <= h+MAX_GAP frames: the frames between are the ball
    hidden on its way) costs its implied speed (camera-compensated, in metres per second at that depth: (v/V0)^2,
    a shot at 30 m/s costs 1.4) plus SKIP_S per second hidden; faster than MAX_SPEED is not the same ball;
  - starting or ending a stretch of the ball's path costs START / END (an isolated peak never pays for itself);
  - dynamic programming (Viterbi) picks the cheapest path.

What it shows per frame (the result's `ball`, the same fields as ball_path.py so everything downstream works):
  TRACKED  (observed) a peak on the path: where the ball was seen;
  MISSING  (bridged)  inside a link: the ball hidden on its way, interpolated between the two sightings with the camera
                      motion; its uncertainty grows with the time to the nearest sighting (`uncertaintyPx`);
  MISSING  (extrapolated) just after a stretch ends: carried on at its last velocity for at most EXTRAPOLATE_S, slowing;
  UNKNOWN  otherwise: no position is invented.
A stretch of the path that never moves, never has a player within reach and does not begin at the picture's edge is left
out (APPEAR_RULE: the match ball appears from a player or at the edge, not in open grass).
Where it is going (every shown frame with pitch positions around it): `pitchVelocity` (m/s along the pitch's length and
width, a least-squares fit over +-VELOCITY_S of the shown path), `heading` (degrees, 0 = towards the right goal) and,
for a moving ball, `forecast`: where it will be FORECAST_S later if it rolls on, slowing by ROLL_DECEL (a ball in the air
is not modelled: its ground projection is not where it is).
"""
import math

import numpy as np

from .ball_path import _chain, _pixels_per_metre, lower_body, within_reach

NODE_FLOOR = .15        # peaks below this are not on any path
VISIBLE_PRIOR = 1.0     # log-odds bonus for "the ball is visible" (it usually is): a linked peak above p ~.27 is worth showing
                        # (tools/ballnet_track_tune.py on the validation windows: .4, 1.0 and 1.6 within one frame of each other,
                        # 183/186 within 15 px; 1.0 ties the best and shows the ball on more frames)
SKIP_S = 3.0            # per second hidden inside a link (the ball hidden on its way between two sightings): a bridge of up
                        # to ~.8 s is cheaper than ending the stretch and starting again (START+END)
START, END = 2.0, .5    # a stretch of the ball's path starting / ending
MAX_GAP_S = 1.0         # longest stretch a link may bridge
V0 = 25.0               # m/s at which a link's speed cost reaches 1
MAX_SPEED = 38.0        # m/s: faster is not the same ball
JUMP = 50.0             # cost of such a link (never taken)
EXTRAPOLATE_S = .3      # seconds a lost ball is carried on at its last velocity
SIGHTING_PX = 3.0       # uncertainty of a sighting (px)
VELOCITY_S = .2         # seconds each side of a frame whose pitch positions give the ball's velocity (least squares)
FORECAST_S = .5         # how far ahead the forecast looks
ROLL_DECEL = 1.5        # m/s^2: a ball rolling on grass slows by about this much (forecast for a ball on the ground)
FORECAST_MIN_SPEED = 1.0   # m/s: slower balls get no forecast (at rest, or dribbled)
HIDDEN_GROWTH = 6.0     # m/s: how fast the uncertainty of a hidden ball grows (a quick change of direction)
# Where the match ball can come from (the research: Maksai et al. 2016, Vorobev et al. 2025): it appears from a player or at
# the picture's edge, it does not materialise in open grass. A stretch of the path that never moves (STILL_M), never has a
# player within APPEAR_REACH_M and does not begin at the picture's edge (EDGE_PX) is a still white thing (a speck of the turf,
# a spare ball behind a goal line), not the match ball: it is left out (APPEAR_RULE).
APPEAR_RULE = True
# The match ball stays near the players (training and validation labels of the Veo match: the nearest player's feet within
# 1.4 m at the median, 5.6 m at the 95th percentile, beyond 12 m on 0.5% of frames; places verified NOT to be the ball:
# 7.7 m at the median, 26% beyond 12 m: spare balls by a bench or a tent, specks of the turf). A peak farther than
# FAR_FREE_M from every player costs up to FAR_COST more (fully from FAR_FULL_M): a sharp spare ball far from play no longer
# beats the match ball among the players, while a ball alone in open space is still followed when nothing else is there.
FAR_FREE_M, FAR_FULL_M, FAR_COST = 6.0, 12.0, 4.0
STILL_M = 1.0
APPEAR_REACH_M = 2.5
EDGE_PX = 40


def _apply(A, x, y):
    p = A @ np.array([x, y, 1.0])
    return p[0]/p[2], p[1]/p[2]


def decode(peaks, times, motions, people, W, H):
    """peaks[i]: [(x, y, p)] of frame i (source px); times[i] seconds; motions[i] = (M, reliable, cut) as the pipeline
    logs them; people[i]: the frame's people (boxes normalized) for the pixels-per-metre estimate. Returns per frame
    None (not on the path) or (node index, link) with link = {'from': h, 'speed': m/s, 'skipped': frames} or None."""
    n = len(peaks)
    T, breaks, unreliable = _chain(motions)
    Tinv = [np.linalg.inv(t) for t in T]
    nodes = [[(x, y, p) for x, y, p in pk if p >= NODE_FLOOR] for pk in peaks]
    emit = [np.array([-math.log(max(p, 1e-4)/max(1-p, 1e-4))-VISIBLE_PRIOR for _, _, p in nd]) for nd in nodes]
    pxm = [np.array([_pixels_per_metre(people[i] or [], y, H) for x, y, p in nd]) for i, nd in enumerate(nodes)]
    if FAR_COST:
        for i, nd in enumerate(nodes):
            for j, (x, y, p) in enumerate(nd):
                d = nearest_player_m(people[i] or [], x, y, W, H, pxm[i][j])
                if d is not None and d > FAR_FREE_M:
                    emit[i][j] += FAR_COST*min(1.0, (d-FAR_FREE_M)/(FAR_FULL_M-FAR_FREE_M))
    fps = (n-1)/max(1e-6, times[-1]-times[0]) if n > 1 else 30.0
    max_gap = max(1, int(round(MAX_GAP_S*fps)))
    best = [np.full(len(nd), np.inf) for nd in nodes]   # cheapest path ending on node j of frame i
    back = [[None]*len(nd) for nd in nodes]              # (h, k, link) or ('start',)
    miss = np.zeros(n)                                   # cheapest path ending in MISS at frame i
    miss_back = [None]*n                                 # ('miss', i-1) or ('end', h, k)
    xys = [np.array([(x, y) for x, y, _ in nd], np.float64).reshape(-1, 2) for nd in nodes]
    unrel = np.cumsum([0]+[int(u) for u in unreliable])  # unreliable camera steps up to each frame
    segment_start = 0
    for i in range(n):
        if breaks[i]:
            segment_start = i
        prev_miss = miss[i-1] if i > 0 else 0.0
        # MISS at i: from MISS at i-1, or a path ending at i-1
        miss[i], miss_back[i] = prev_miss, ('miss', i-1)
        if i > 0 and len(nodes[i-1]):
            k = int(np.argmin(best[i-1]))
            if best[i-1][k]+END < miss[i]:
                miss[i], miss_back[i] = best[i-1][k]+END, ('end', i-1, k)
        if not nodes[i]:
            continue
        # start a stretch here (every node): after MISS at i-1, or right after a stretch that ended at i-1 (a switch from
        # one object to another needs no empty frame between them); or link from a node at frame h (within max_gap)
        start_from = ('miss', i-1)
        start_base = prev_miss
        if i > 0 and len(nodes[i-1]):
            k_end = int(np.argmin(best[i-1]))
            if best[i-1][k_end]+END < start_base:
                start_base, start_from = best[i-1][k_end]+END, ('node', i-1, k_end)
        cost = np.full(len(nodes[i]), start_base+START)
        src_h = np.full(len(nodes[i]), -1)
        src_k = np.zeros(len(nodes[i]), int)
        src_v = np.zeros(len(nodes[i]))
        for h in range(i-1, max(segment_start, i-max_gap)-1, -1):
            if not nodes[h]:
                continue
            ok = np.isfinite(best[h])
            if not ok.any():
                continue
            A = T[i] @ Tinv[h]
            q = np.c_[xys[h], np.ones(len(xys[h]))] @ A.T
            q = q[:, :2]/q[:, 2:3]
            d_px = np.hypot(xys[i][:, None, 0]-q[None, :, 0], xys[i][:, None, 1]-q[None, :, 1])   # (j, k)
            m = .5*(pxm[h][None, :]+pxm[i][:, None])
            dt = max(1e-6, times[i]-times[h])
            v = d_px/np.maximum(m, 1e-3)/dt
            skipped = i-h-1
            hidden_s = max(0.0, dt-(times[i]-times[i-1])) if skipped else 0.0
            pen = SKIP_S*hidden_s+(.3*(unrel[i+1]-unrel[h+1]) if skipped else 0.0)
            c = best[h][None, :]+pen+(v/V0)**2+np.where(v > MAX_SPEED, JUMP, 0.0)
            c = np.where(ok[None, :], c, np.inf)
            kk = np.argmin(c, axis=1)
            cj = c[np.arange(len(kk)), kk]
            better = cj < cost
            cost = np.where(better, cj, cost)
            src_h = np.where(better, h, src_h)
            src_k = np.where(better, kk, src_k)
            src_v = np.where(better, v[np.arange(len(kk)), kk], src_v)
        best[i] = cost+emit[i]
        for j in range(len(nodes[i])):
            if src_h[j] < 0:
                back[i][j] = ('start', start_from)
            else:
                h = int(src_h[j])
                back[i][j] = (h, int(src_k[j]), {'from': h, 'speed': float(src_v[j]), 'skipped': i-h-1})
    # the cheapest end: MISS at the last frame, or a node of the last frame
    path = [None]*n
    state = ('miss', n-1)
    end_cost = miss[n-1] if n else 0.0
    for j in range(len(nodes[n-1]) if n else 0):
        if best[n-1][j] < end_cost:
            end_cost, state = best[n-1][j], ('node', n-1, j)
    while state is not None:
        if state[0] == 'miss':
            i = state[1]
            if i < 0:
                break
            mb = miss_back[i]
            state = ('node', mb[1], mb[2]) if mb[0] == 'end' else (('miss', i-1) if i > 0 else None)
        else:
            _, i, j = state
            src = back[i][j]
            x, y, p = nodes[i][j]
            if src[0] == 'start':
                path[i] = ((x, y, p), None)
                state = src[1] if i > 0 else None
            else:
                h, k, link = src
                path[i] = ((x, y, p), link)
                state = ('node', h, k)
    return path, T, Tinv


def velocities(frames, size=(105.0, 68.0), min_confidence=None):
    """Add pitchVelocity, heading and forecast to the shown balls of `frames` (their 'pitch' positions, normalized),
    within each continuous stretch of shown frames whose pitch positions are trusted (min_confidence: the ball's
    pitchConfidence at least this; None: every pitch position). A fit faster than MAX_SPEED is the registration
    moving, not the ball: no velocity is given."""
    L, Wd = size
    n = len(frames)
    times = [f['time'] for f in frames]
    fps = (n-1)/max(1e-6, times[-1]-times[0]) if n > 1 else 30.0
    k = max(1, int(round(VELOCITY_S*fps)))
    shown = [f['ball'].get('state') in ('TRACKED', 'MISSING') and f['ball'].get('pitch') is not None
             and (min_confidence is None or (f['ball'].get('pitchConfidence') or 0.0) >= min_confidence) for f in frames]
    for i in range(n):
        if not shown[i]:
            continue
        lo = i
        while lo > max(0, i-k) and shown[lo-1]:
            lo -= 1
        hi = i
        while hi < min(n-1, i+k) and shown[hi+1]:
            hi += 1
        if hi-lo < 2:
            continue
        t = np.array(times[lo:hi+1])
        xy = np.array([[frames[j]['ball']['pitch'][0]*L, frames[j]['ball']['pitch'][1]*Wd] for j in range(lo, hi+1)])
        tc = t-t.mean()
        den = float((tc**2).sum())
        if den <= 0:
            continue
        vx, vy = float((tc*(xy[:, 0]-xy[:, 0].mean())).sum()/den), float((tc*(xy[:, 1]-xy[:, 1].mean())).sum()/den)
        speed = math.hypot(vx, vy)
        if speed > MAX_SPEED:
            continue
        b = frames[i]['ball']
        b['pitchVelocity'] = [round(vx, 2), round(vy, 2)]
        b['heading'] = round(math.degrees(math.atan2(vy, vx)), 1)
        if speed >= FORECAST_MIN_SPEED:
            tau = min(FORECAST_S, speed/ROLL_DECEL)
            d = speed*tau-.5*ROLL_DECEL*tau*tau
            fx = b['pitch'][0]*L+vx/speed*d
            fy = b['pitch'][1]*Wd+vy/speed*d
            b['forecast'] = {'seconds': FORECAST_S, 'pitch': [round(min(1.05, max(-.05, fx/L)), 4), round(min(1.05, max(-.05, fy/Wd)), 4)],
                             'model': f'rolling, {ROLL_DECEL} m/s^2'}


def finalize(frames, peaks, motions, W, H, to_pitch=None):
    """Rewrite frames[i]['ball'] from the decoded path (the previous ball is kept as `previous`). Returns a report.
    Velocities and forecasts are added afterwards (velocities), once the pitch positions' confidence is known."""
    n = len(frames)
    times = [f['time'] for f in frames]
    people = [[p for p in f.get('people', []) if p.get('state') != 'rejected'] for f in frames]
    path, T, Tinv = decode(peaks, times, motions, people, W, H)
    dropped = still_unattended(path, T, Tinv, people, W, H) if APPEAR_RULE else []
    for i in dropped:
        path[i] = None
    out = [None]*n
    seen = [i for i in range(n) if path[i] is not None]
    for i in seen:
        (x, y, p), link = path[i]
        out[i] = {'state': 'TRACKED', 'observed': True, 'origin': 'BALLNET', 'x': x, 'y': y, 'score': p,
                  'speed': None if link is None else link['speed']}
        if link is not None and link['skipped']:
            h = link['from']
            (ax, ay, ap), _ = path[h]
            for m in range(h+1, i):
                s = (times[m]-times[h])/max(1e-6, times[i]-times[h])
                pa = _apply(T[m] @ Tinv[h], ax, ay)
                pb = _apply(T[m] @ Tinv[i], x, y)
                bx, by = (1-s)*pa[0]+s*pb[0], (1-s)*pa[1]+s*pb[1]
                hidden = min(times[m]-times[h], times[i]-times[m])
                out[m] = {'state': 'MISSING', 'observed': False, 'origin': 'INTERPOLATION', 'x': bx, 'y': by, 'score': None,
                          'speed': link['speed'], 'hidden': hidden, 'missingFor': times[m]-times[h]}
    # stretch ends: carry the ball on briefly at its last velocity
    for i in seen:
        nxt = i+1
        if nxt >= n or out[nxt] is not None:
            continue
        link = path[i][1]
        if link is None:
            continue
        h = link['from']
        (hx, hy, _), _ = path[h]
        dt = max(1e-6, times[i]-times[h])
        px, py = _apply(T[i] @ Tinv[h], hx, hy)
        vx, vy = (path[i][0][0]-px)/dt, (path[i][0][1]-py)/dt
        m = nxt
        while m < n and out[m] is None and times[m]-times[i] <= EXTRAPOLATE_S:
            tau = times[m]-times[i]
            decay = tau*(1-tau/(2*EXTRAPOLATE_S))     # slows to a stop over the window
            ex, ey = _apply(T[m] @ Tinv[i], path[i][0][0]+vx*decay, path[i][0][1]+vy*decay)
            if not (0 <= ex < W and 0 <= ey < H):
                break
            out[m] = {'state': 'MISSING', 'observed': False, 'origin': 'EXTRAPOLATION', 'x': ex, 'y': ey, 'score': None,
                      'speed': None, 'hidden': tau, 'missingFor': tau}
            m += 1
    counts = {'TRACKED': 0, 'MISSING': 0, 'UNKNOWN': 0}
    for i, f in enumerate(frames):
        o = out[i]
        prev = f.get('ball')
        if o is None:
            ball = {'state': 'UNKNOWN', 'phase': 'BALLNET', 'confidence': 0.0, 'source': 'BALLNET', 'origin': 'UNKNOWN', 'motion': 'UNKNOWN'}
        else:
            pxm = _pixels_per_metre(people[i], o['y'], H)
            d = max(4.0, .22*pxm)
            if o['observed']:
                unc = SIGHTING_PX
                conf = round(min(.99, o['score']), 3)
            else:
                unc = SIGHTING_PX+HIDDEN_GROWTH*pxm*o['hidden']
                conf = round(max(.05, .8*math.exp(-o['hidden']/.6)), 3)
            speed = o.get('speed')
            ball = {'state': o['state'], 'phase': 'BALLNET', 'observed': o['observed'], 'confidence': conf, 'source': 'BALLNET',
                    'origin': o['origin'], 'center': [round(o['x']/W, 5), round(o['y']/H, 5)],
                    'box': [round((o['x']-d/2)/W, 5), round((o['y']-d/2)/H, 5), round(d/W, 5), round(d/H, 5)],
                    'uncertaintyPx': round(unc, 1), 'speed': None if speed is None else round(speed, 2),
                    'motion': 'OCCLUDED' if not o['observed'] else ('UNKNOWN' if speed is None else 'STATIONARY' if speed < 1.0 else 'ROLLING' if speed < 8.0 else 'FAST')}
            if o['observed']:
                ball['visual'] = round(o['score'], 3)
            else:
                ball['missingFor'] = round(o['missingFor'], 2)
            lower = lower_body(people[i], o['x'], o['y'], W, H)
            if lower and lower[0] is not None:
                ball['nearTrack'] = lower[0]
            if to_pitch is not None:
                q = to_pitch(i, (o['x'], o['y']+d/2))
                if q is not None:
                    ball['pitch'] = [round(float(q[0]), 4), round(float(q[1]), 4)]
        if prev is not None:
            ball['previous'] = {k: prev[k] for k in ('state', 'center', 'origin') if k in prev}
        counts[ball['state']] += 1
        f['ball'] = ball
    return {'states': {k: round(v/max(1, n), 3) for k, v in counts.items()}, 'frames': n, 'droppedStillUnattended': len(dropped)}


def nearest_player_m(people, x, y, W, H, pxm):
    """Metres from (x, y) to the nearest person's feet (image rows foreshortened 2x, as ball_path.within_reach), or None
    when the frame has nobody."""
    best = None
    for p in people:
        bx, by, bw, bh = p['box']
        if bw <= 0 or bh <= 0:
            continue
        m = math.hypot(x-(bx+bw/2)*W, 2.0*(y-(by+bh)*H))/max(pxm, 1e-3)
        if best is None or m < best:
            best = m
    return best


def still_unattended(path, T, Tinv, people, W, H):
    """Frames of the stretches of `path` (runs of linked sightings) that never move more than STILL_M (camera-
    compensated, at the first sighting's depth), never have a player's feet within APPEAR_REACH_M and do not begin
    within EDGE_PX of the picture's edge."""
    n = len(path)
    stretches, cur = [], []
    for i in range(n):
        if path[i] is None:
            continue
        link = path[i][1]
        if link is None or not cur or link['from'] != cur[-1]:
            if cur:
                stretches.append(cur)
            cur = []
        cur.append(i)
    if cur:
        stretches.append(cur)
    out = []
    for st in stretches:
        i0 = st[0]
        (x0, y0, _), _ = path[i0]
        pxm0 = _pixels_per_metre(people[i0] or [], y0, H)
        far = 0.0
        for j in st[1:]:
            (x, y, _), _ = path[j]
            qx, qy = _apply(T[i0] @ Tinv[j], x, y)
            far = max(far, math.hypot(qx-x0, qy-y0)/max(pxm0, 1e-3))
        if far >= STILL_M:
            continue
        if min(x0, y0, W-1-x0, H-1-y0) <= EDGE_PX:
            continue
        attended = False
        for j in st:
            (x, y, _), _ = path[j]
            ppl = people[j] or []
            if within_reach(ppl, x, y, W, H, _pixels_per_metre(ppl, y, H), reach=APPEAR_REACH_M) is not None:
                attended = True
                break
        if not attended:
            out += st
    return out
