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
  MISSING  (held)     hidden at a player: the path stopped with the ball at a person and came back at the same person
                      (or, when it did not, for HELD_TAIL_S): shown at that person, origin HELD, `heldBy` the track;
  MISSING  (extrapolated) just after a stretch ends: carried on at its last velocity for at most EXTRAPOLATE_S, slowing;
  UNKNOWN  otherwise: no position is invented.
A thing that lies still while the path follows a moving ball elsewhere is not the match ball, and neither is one that
never moves, never has a player within reach and did not come into the picture at its edge (APPEAR_RULE: the match ball
appears from a player or at the edge, not in open grass): their peaks are taken out and the path decoded again. Peaks on a burned-in
overlay (the same pixels for many seconds while the camera moves: a logo, a clock) are left out before decoding.
Where it is going (every shown frame with pitch positions around it): `pitchVelocity` (m/s along the pitch's length and
width, a least-squares fit over +-VELOCITY_S of the shown path), `heading` (degrees, 0 = towards the right goal) and,
for a moving ball, `forecast`: where it will be FORECAST_S later if it rolls on, slowing by ROLL_DECEL.
Where the run's registration is trusted (`geometry`, FLIGHTS below), the camera's place makes the picture three-
dimensional (soccer/ball_flight.py): peaks where the match ball cannot be at any height are left out, and a ball in the
air is followed as a flight (gravity, drag, spin): shown along its arc where it is hidden, with its height, the point of
the pitch under it and where it goes (`forecast` model 'flight').
"""
import math

import numpy as np

from . import ball_flight
from .ball_path import _chain, _pixels_per_metre, lower_body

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
# Who can be "at" the ball. A run knows more than boxes: a person may be a sideline official or a referee (state
# 'nontarget'), a track too young to have a role ('candidate': half of them are spectators and substitutes at the
# touchline), or outside the field ('rejected'). None of them makes a still ball the match ball, holds it for the HELD
# state or counts as the player a peak is near: a ball lying by the spectators' bags with a spectator standing at it was
# shown as the match ball otherwise (validation, Veo match, second half). The people's size still gives the scale.
NOT_PLAYING = ('rejected', 'nontarget', 'candidate')
# Still things. Peaks that stay at one place of the ground (within STILL_M of where they began, seen for STILL_THING_S
# or longer with gaps up to STILL_GAP_S) are one thing: a ball at rest, a spare ball, a bag, a painted mark the model
# took for a ball. Two rules decide whether it can be the match ball, both over the thing's whole life (a path stretch
# on it may be cut by a missed frame):
#   - while it lay still, mostly alone (a player within APPEAR_REACH_M for less than half its life), the path followed
#     a ball in play somewhere else (SPARE_SIGHTINGS sightings at least SPARE_APART_M away): there is one match ball and
#     it is the one being played, so the still thing is not it. "In
#     play" must be beyond doubt, because what moves is not always a ball (a white shoe moves with its player, and a
#     first version that took any moving stretch for the ball threw the match ball at rest out, validation): the
#     stretch is sure on average (FREE_SCORE), was at a player at some time (a kick-about of substitutes behind the
#     touchline is not the match), and has FREE_SIGHTINGS sightings that are fast (FREE_SPEED, measured over +-FREE_SPAN_S)
#     and clear of every person, outside the boxes and FREE_M from the feet, which a shoe, a head or a hand never is;
#   - it never moves, no player ever comes within APPEAR_REACH_M of it and it did not come into the picture at its edge
#     (APPEAR_RULE above).
# Such a thing is not just left out of what is shown: its peaks are taken out of the candidates and the path is decoded
# again (up to PEEL_ROUNDS times), so that the match ball, seen less surely at the same time, is followed instead of
# the thing or of nothing.
STILL_THING_S = 1.0
STILL_GAP_S = 1.0
SPARE_SIGHTINGS = 5
SPARE_APART_M = 3.0
FREE_SCORE = .5
FREE_SIGHTINGS = 8
FREE_M = 1.5
FREE_SPEED = 3.0        # m/s
FREE_SPAN_S = .25
# Chained camera motion drifts over many seconds (a thing at rest seems to creep, by metres in a 30 s stretch): whether a
# stretch moves is therefore measured between sightings at most MOVE_SPAN_S apart.
MOVE_SPAN_S = 2.0
PEEL_ROUNDS = 3
# Burned-in overlays (a broadcaster's logo, the colon of a clock, a watermark) stay on the same pixels while the camera
# moves, so against the ground they look like something moving: the opposite of a painted mark, and nothing the stillness
# rule sees. A place of the picture (OVERLAY_CELL px) is such an overlay when, in at least OVERLAY_SECONDS different
# seconds and OVERLAY_SHARE of the decoded stretch's seconds, it has a peak that was on the same pixels (within
# OVERLAY_FIXED_PX) about a second earlier although the ground under it moved by OVERLAY_PAN_PX or more meanwhile (the
# camera was panning and the thing did not go with the ground). Its peaks are left out before the path is decoded. The pan is measured over one second at a time
# because chained camera motion drifts over many seconds (with a camera at rest a ball at rest must not look like an
# overlay); a ball the camera follows may stay on one place of the picture for a second or two, not in a sixth of a
# segment's seconds; with a camera that never moves the rule does nothing (the overlay is then as still as a painted
# mark and the stillness rule covers it).
# The ball hidden at a player (the research's explicit "held by player j" state: Maksai et al. 2016, Vorobev et al. 2025).
# When the path stops with the ball at a person (inside the person's box widened by HELD_BOX: at the feet, in the hands)
# and starts again at the same person within HELD_MAX_S, the ball was with that person all along: the frames between are
# shown at the person, at the ball's place in the person's box (sliding from where it went out of sight to where it came
# back), origin HELD. When it does not come back there, it is shown with the person for HELD_TAIL_S only (it may have
# been played on unseen). The person is followed from frame to frame by the track id when there is one, else by
# overlapping boxes (HELD_IOU).
# Both sightings must be worth believing: each the end of a stretch of HELD_SIGHTINGS sightings or more that is sure on
# average (HELD_SCORE). A white shoe the model takes for the ball is "at a person" by nature: a doubtful peak at a
# player before and after would otherwise put the ball at that player's feet for seconds (validation).
HELD = True
HELD_BOX = .2
HELD_MAX_S = 5.0
HELD_TAIL_S = .4
HELD_IOU = .2
HELD_SIGHTINGS = 5
HELD_SCORE = .5
OVERLAY_CELL = 4
OVERLAY_SECONDS = 4
OVERLAY_SHARE = .15
OVERLAY_PAN_PX = 8.0
OVERLAY_FIXED_PX = 2.0
OVERLAY_SPAN_S = (.5, 1.5)
# Where the match ball can be and the ball in the air (soccer/ball_flight.py), on frames whose registration is trusted,
# with the camera's place (the run's match camera, else found from the homographies themselves):
#   - a peak whose sight line misses the field (its lines widened by ball_flight.MARGIN_M) by more than MISS_M at every
#     height from the grass to ball_flight.ZMAX is not the ball in play (below the near touchline: a bench, a
#     photographer, the near stands, a watermark): it is left out;
#   - a peak over the field only LIFT_M or more above the grass (above the far touchline: the boards, the far stands) is
#     the ball only in the air: unless it is a sighting of a flight it costs AIR_ONLY_COST more (None: it is left out).
#     Not left out: a low camera (an amateur's on a pole ~5 m up) sees a corner from the far flag nearly edge on, and
#     its flight does not fit the pictures to RMS_PX there (the registration's few px are metres in 3D), while the ball
#     plainly crosses the picture: the plain tracker follows it, at a price that stray peaks in the stands do not pay;
#   - a flight (ball_flight.find: a run of peaks that a ball under gravity, drag and spin explains) is the ball in the
#     air: its sightings are not "far from every player" (FAR_COST measures on the grass, where that ball is not), they
#     are worth FLIGHT_BONUS more, a link between two of them pays no speed (the flight explains it) and FLIGHT_SKIP of
#     the price per hidden second, up to FLIGHT_GAP_S; the frames between are shown along the flight's picture, with
#     its height and the point of the pitch under it (`pitch`; where the sight line meets the grass stays as
#     `pitchProjected`). Tied to the grass at a kick or a trap (ball_flight.find) a flight places the ball within ~1.5 m
#     (AIR_SIGMA_M), untied only within metres (one camera cannot tell near and held up by spin from far and falling
#     freely): its pitch positions get the registration's confidence times AIR_TRUST.
FLIGHTS = True
MISS_M = 3.0
LIFT_M = 1.5
AIR_ONLY_COST = 1.0
FLIGHT_BONUS = 1.0
FLIGHT_SKIP = .3
FLIGHT_GAP_S = 2.5
AIR_SIGMA_M = (1.5, 6.0)
AIR_TRUST = (.9, .45)


def _apply(A, x, y):
    p = A @ np.array([x, y, 1.0])
    return p[0]/p[2], p[1]/p[2]


def decode(peaks, times, motions, people, W, H, players=None, flight_of=None, air_only=None):
    """peaks[i]: [(x, y, p)] of frame i (source px); times[i] seconds; motions[i] = (M, reliable, cut) as the pipeline
    logs them; people[i]: the frame's people (boxes normalized) for the pixels-per-metre estimate; players[i]: those of
    them the ball can be near (default: all of them); flight_of[i]: {(x, y): flight} of the frame's peaks that are
    sightings of a flight, air_only[i]: {(x, y)} of those only the ball in the air can be, no flight's (FLIGHTS). Returns per frame None (not on the path) or (node index, link) with
    link = {'from': h, 'speed': m/s, 'skipped': frames} (and 'flight' when both ends are sightings of one) or None."""
    n = len(peaks)
    T, breaks, unreliable = _chain(motions)
    Tinv = [np.linalg.inv(t) for t in T]
    nodes = [[(x, y, p) for x, y, p in pk if p >= NODE_FLOOR] for pk in peaks]
    emit = [np.array([-math.log(max(p, 1e-4)/max(1-p, 1e-4))-VISIBLE_PRIOR for _, _, p in nd]) for nd in nodes]
    pxm = [np.array([_pixels_per_metre(people[i] or [], y, H) for x, y, p in nd]) for i, nd in enumerate(nodes)]
    fl = [np.array([flight_of[i].get((x, y), -1) if flight_of else -1 for x, y, _ in nd], int) for i, nd in enumerate(nodes)]
    sightings = {}                                       # flight -> [(frame, node)], in frame order
    for i in range(n):
        for j in np.nonzero(fl[i] >= 0)[0]:
            sightings.setdefault(int(fl[i][j]), []).append((i, int(j)))
            emit[i][j] -= FLIGHT_BONUS
    if air_only and AIR_ONLY_COST:
        for i, nd in enumerate(nodes):
            if air_only[i]:
                for j, (x, y, p) in enumerate(nd):
                    if (x, y) in air_only[i] and fl[i][j] < 0:
                        emit[i][j] += AIR_ONLY_COST
    if FAR_COST:
        for i, nd in enumerate(nodes):
            for j, (x, y, p) in enumerate(nd):
                if fl[i][j] >= 0:
                    continue                             # in the air: the grass under its picture says nothing
                d = nearest_player_m((players or people)[i] or [], x, y, W, H, pxm[i][j])
                if d is not None and d > FAR_FREE_M:
                    emit[i][j] += FAR_COST*min(1.0, (d-FAR_FREE_M)/(FAR_FULL_M-FAR_FREE_M))
    fps = (n-1)/max(1e-6, times[-1]-times[0]) if n > 1 else 30.0
    max_gap = max(1, int(round(MAX_GAP_S*fps)))
    flight_gap = max(max_gap, int(round(FLIGHT_GAP_S*fps)))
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
        src_f = np.zeros(len(nodes[i]), bool)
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
            same = (fl[i][:, None] >= 0) & (fl[i][:, None] == fl[h][None, :])
            if same.any():
                c = np.where(same, best[h][None, :]+FLIGHT_SKIP*pen, c)      # the flight explains the move
            c = np.where(ok[None, :], c, np.inf)
            kk = np.argmin(c, axis=1)
            cj = c[np.arange(len(kk)), kk]
            better = cj < cost
            cost = np.where(better, cj, cost)
            src_h = np.where(better, h, src_h)
            src_k = np.where(better, kk, src_k)
            src_v = np.where(better, v[np.arange(len(kk)), kk], src_v)
            src_f = np.where(better, same[np.arange(len(kk)), kk], src_f)
        for j in np.nonzero(fl[i] >= 0)[0]:              # a flight bridges longer: from its earlier sightings
            for h, k in sightings[int(fl[i][j])]:
                if h >= i-max_gap:
                    break
                if h < max(segment_start, i-flight_gap) or not np.isfinite(best[h][k]):
                    continue
                hidden_s = max(0.0, times[i]-times[h]-(times[i]-times[i-1]))
                c = best[h][k]+FLIGHT_SKIP*(SKIP_S*hidden_s+.3*(unrel[i+1]-unrel[h+1]))
                if c < cost[j]:
                    cost[j], src_h[j], src_k[j], src_v[j], src_f[j] = c, h, k, 0.0, True
        best[i] = cost+emit[i]
        for j in range(len(nodes[i])):
            if src_h[j] < 0:
                back[i][j] = ('start', start_from)
            else:
                h = int(src_h[j])
                link = {'from': h, 'speed': float(src_v[j]), 'skipped': i-h-1}
                if src_f[j]:
                    link['flight'] = int(fl[i][j])
                back[i][j] = (h, int(src_k[j]), link)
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


def burned_in(peaks, times, T, Tinv):
    """The cells (x // OVERLAY_CELL, y // OVERLAY_CELL) of the picture that hold a burned-in overlay: see OVERLAY_CELL."""
    seen = {}
    for i, pk in enumerate(peaks):
        for x, y, p in pk:
            if p >= NODE_FLOOR:
                seen.setdefault((int(x//OVERLAY_CELL), int(y//OVERLAY_CELL)), []).append((i, x, y))
    if not seen:
        return set()
    need = max(OVERLAY_SECONDS, OVERLAY_SHARE*(times[-1]-times[0]))
    lo, hi = OVERLAY_SPAN_S
    blocked = set()
    for (cx, cy), own in seen.items():
        if len({int(times[i]) for i, _, _ in own}) < need:
            continue
        near = sorted(q for dx in (-1, 0, 1) for dy in (-1, 0, 1) for q in seen.get((cx+dx, cy+dy), ()))
        panned = set()
        k = 0
        for j, xj, yj in own:               # a sighting here and one about a second earlier on the same pixels ...
            if int(times[j]) in panned:
                continue
            while k < len(near) and times[j]-times[near[k][0]] > hi:
                k += 1
            for i, xi, yi in near[k:]:
                if times[j]-times[i] < lo:
                    break
                if math.hypot(xi-xj, yi-yj) > OVERLAY_FIXED_PX:
                    continue
                qx, qy = _apply(T[j] @ Tinv[i], xi, yi)   # ... while the ground under them moved on
                if math.hypot(qx-xi, qy-yi) >= OVERLAY_PAN_PX:
                    panned.add(int(times[j]))
                    break
        if len(panned) >= need:
            blocked.add((cx, cy))
    return blocked


def _holder(persons, x, y, W, H):
    """The person the point is at: inside the box widened by HELD_BOX, the one whose feet are nearest (in box heights)."""
    best = None
    for p in persons:
        bx, by, bw, bh = p['box']
        if bw <= 0 or bh <= 0:
            continue
        if not ((bx-HELD_BOX*bw)*W <= x <= (bx+bw+HELD_BOX*bw)*W and (by-HELD_BOX*bh)*H <= y <= (by+bh+HELD_BOX*bh)*H):
            continue
        d = math.hypot(x-(bx+bw/2)*W, y-(by+bh)*H)/max(1e-6, bh*H)
        if best is None or d < best[0]:
            best = (d, p)
    return best[1] if best else None


def _follow(person, persons):
    """The same person among the next frame's people: the same track id, else the most overlapping box."""
    track = person.get('track')
    if track is not None:
        for p in persons:
            if p.get('track') == track:
                return p
    ax, ay, aw, ah = person['box']
    best = None
    for p in persons:
        bx, by, bw, bh = p['box']
        iw, ih = min(ax+aw, bx+bw)-max(ax, bx), min(ay+ah, by+bh)-max(ay, by)
        if iw <= 0 or ih <= 0:
            continue
        iou = iw*ih/(aw*ah+bw*bh-iw*ih)
        if iou >= HELD_IOU and (best is None or iou > best[0]):
            best = (iou, p)
    return best[1] if best else None


def held(out, people, times, W, H):
    """Fill the hides of `out` (finalize's per-frame entries) where the ball is with a person: see HELD. Returns the
    number of frames filled."""
    n = len(out)
    seen = [i for i in range(n) if out[i] is not None and out[i]['observed']]
    # how sure the stretch of shown frames around each sighting is: (sightings, mean score) of its run of sightings and bridges
    sure = {}
    run = []
    for i in range(n+1):
        if i < n and out[i] is not None and (out[i]['observed'] or out[i]['origin'] == 'INTERPOLATION'):
            run.append(i)
            continue
        obs = [k for k in run if out[k]['observed']]
        ok = len(obs) >= HELD_SIGHTINGS and sum(out[k]['score'] for k in obs)/len(obs) >= HELD_SCORE
        for k in obs:
            sure[k] = ok
        run = []
    filled = 0
    for a, b in zip(seen, seen[1:]+[None]):
        if a+1 >= n or (b is not None and b == a+1) or not sure.get(a):
            continue
        nxt = out[a+1]
        if nxt is not None and nxt['origin'] == 'INTERPOLATION':
            continue                                   # a short hide the path bridged itself
        person = _holder(people[a], out[a]['x'], out[a]['y'], W, H)
        if person is None:
            continue
        bx, by, bw, bh = person['box']
        rel0 = ((out[a]['x']-bx*W)/(bw*W), (out[a]['y']-by*H)/(bh*H))
        end = b if b is not None else n
        boxes = {}
        cur = person
        for i in range(a+1, end):
            cur = _follow(cur, people[i])
            if cur is None or times[i]-times[a] > HELD_MAX_S:
                break
            boxes[i] = cur
        back = None
        if b is not None and sure.get(b) and (b-1 in boxes or b == a+1) and times[b]-times[a] <= HELD_MAX_S:
            at_b = _follow(boxes[b-1], people[b])
            if at_b is not None and _holder([at_b], out[b]['x'], out[b]['y'], W, H) is not None:
                cx, cy, cw, ch = at_b['box']
                back = ((out[b]['x']-cx*W)/(cw*W), (out[b]['y']-cy*H)/(ch*H))
        for i in range(a+1, end):
            if i not in boxes:
                break
            since = times[i]-times[a]
            if back is None and since > HELD_TAIL_S:
                break
            u = since/max(1e-6, times[b]-times[a]) if back is not None else 0.0
            rx, ry = (rel0[0]+u*(back[0]-rel0[0]), rel0[1]+u*(back[1]-rel0[1])) if back is not None else rel0
            cx, cy, cw, ch = boxes[i]['box']
            hidden = min(since, times[b]-times[i]) if back is not None else since
            out[i] = {'state': 'MISSING', 'observed': False, 'origin': 'HELD', 'x': (cx+rx*cw)*W, 'y': (cy+ry*ch)*H, 'score': None, 'speed': None,
                      'hidden': hidden, 'missingFor': since, 'heldBy': boxes[i].get('track'), 'spread': .5*ch*H, 'sure': back is not None}
            filled += 1
    return filled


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
        if not shown[i] or frames[i]['ball'].get('height') is not None:
            continue                                     # a ball in a flight has its own (airborne)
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


def finalize(frames, peaks, motions, W, H, to_pitch=None, geometry=None):
    """Rewrite frames[i]['ball'] from the decoded path (the previous ball is kept as `previous`). Returns a report.
    Velocities and forecasts are added afterwards (velocities), once the pitch positions' confidence is known; a ball in
    a flight gets them here. geometry: the frames' cameras (ball_flight.Geometry) for where the ball can be and the ball
    in the air (FLIGHTS), or None."""
    n = len(frames)
    times = [f['time'] for f in frames]
    people = [[p for p in f.get('people', []) if p.get('state') != 'rejected'] for f in frames]
    players = [[p for p in ppl if p.get('state') not in NOT_PLAYING] for ppl in people]
    T0, breaks0, _ = _chain(motions)
    overlay = burned_in(peaks, times, T0, [np.linalg.inv(t) for t in T0]) if n else set()
    on_overlay = 0
    if overlay:
        kept = [[q for q in pk if (int(q[0]//OVERLAY_CELL), int(q[1]//OVERLAY_CELL)) not in overlay] for pk in peaks]
        on_overlay = sum(len(a)-len(b) for a, b in zip(peaks, kept))
        peaks = kept
    flights, flight_of, air_only, air = [], None, None, {}
    if FLIGHTS and geometry is not None and n:
        peaks, flights, flight_of, air_only, air = in_the_air(peaks, times, T0, breaks0, players, W, H, geometry)
    peeled = spares = 0
    Tinv0 = [np.linalg.inv(t) for t in T0]
    for attempt in range(PEEL_ROUNDS+1):
        path, T, Tinv = decode(peaks, times, motions, people, W, H, players, flight_of, air_only)
        things = still_things(peaks, times, T0, Tinv0, people, H)
        spare = spare_things(things, path, T, Tinv, people, players, times, W, H)
        dropped, gone = still_unattended(path, T, Tinv, people, W, H, players, things, times) if APPEAR_RULE else ([], [])
        if not (dropped or spare) or attempt == PEEL_ROUNDS:
            break
        out_of = {}                             # the peaks to take out of the candidates: (frame index, x, y)
        for c in spare+gone:
            for i, (x, y) in c['at'].items():
                out_of.setdefault(i, []).append((x, y))
        for i in dropped:
            out_of.setdefault(i, []).append(path[i][0][:2])
        peaks = [[q for q in pk if not any(abs(q[0]-x) < 1e-6 and abs(q[1]-y) < 1e-6 for x, y in out_of[i])] if i in out_of else pk
                 for i, pk in enumerate(peaks)]
        peeled += len(dropped)
        spares += len(spare)
    for i in dropped:
        path[i] = None
    out = [None]*n
    seen = [i for i in range(n) if path[i] is not None]
    for i in seen:
        (x, y, p), link = path[i]
        out[i] = {'state': 'TRACKED', 'observed': True, 'origin': 'BALLNET', 'x': x, 'y': y, 'score': p,
                  'speed': None if link is None else link['speed'], 'flight': flight_of[i].get((x, y)) if flight_of else None}
        if link is not None and link['skipped']:
            h = link['from']
            (ax, ay, ap), _ = path[h]
            fid = link.get('flight')
            for m in range(h+1, i):
                q = _flight_pixel(flights[fid]['flight'], times[m], geometry.cameras[m]) if fid is not None else None
                if q is None:
                    s = (times[m]-times[h])/max(1e-6, times[i]-times[h])
                    pa = _apply(T[m] @ Tinv[h], ax, ay)
                    pb = _apply(T[m] @ Tinv[i], x, y)
                    q = (1-s)*pa[0]+s*pb[0], (1-s)*pa[1]+s*pb[1]
                    along = None
                else:
                    along = fid
                hidden = min(times[m]-times[h], times[i]-times[m])
                out[m] = {'state': 'MISSING', 'observed': False, 'origin': 'INTERPOLATION', 'x': q[0], 'y': q[1], 'score': None,
                          'speed': link['speed'], 'hidden': hidden, 'missingFor': times[m]-times[h], 'flight': along}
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
        fid = out[i].get('flight')
        m = nxt
        while m < n and out[m] is None and times[m]-times[i] <= EXTRAPOLATE_S:
            tau = times[m]-times[i]
            q = _flight_pixel(flights[fid]['flight'], times[m], geometry.cameras[m]) if fid is not None else None
            along = q is not None                         # on along the flight's arc, else at the last velocity
            if not along:
                decay = tau*(1-tau/(2*EXTRAPOLATE_S))     # slows to a stop over the window
                q = _apply(T[m] @ Tinv[i], path[i][0][0]+vx*decay, path[i][0][1]+vy*decay)
            ex, ey = q
            if not (0 <= ex < W and 0 <= ey < H):
                break
            out[m] = {'state': 'MISSING', 'observed': False, 'origin': 'EXTRAPOLATION', 'x': ex, 'y': ey, 'score': None,
                      'speed': None, 'hidden': tau, 'missingFor': tau, 'flight': fid if along else None}
            m += 1
    held_frames = held(out, players, times, W, H) if HELD else 0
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
            elif o['origin'] == 'HELD':
                unc = SIGHTING_PX+o['spread']             # somewhere at that person
                conf = .5 if o['sure'] else .3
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
                if o['origin'] == 'HELD' and o.get('heldBy') is not None:
                    ball['heldBy'] = o['heldBy']
            lower = lower_body(players[i], o['x'], o['y'], W, H)
            if lower and lower[0] is not None:
                ball['nearTrack'] = lower[0]
            if to_pitch is not None:
                q = to_pitch(i, (o['x'], o['y']+d/2))
                if q is not None:
                    ball['pitch'] = [round(float(q[0]), 4), round(float(q[1]), 4)]
            if o.get('flight') is not None:
                airborne(ball, flights[o['flight']], o['flight'], times[i], geometry, i)
        if prev is not None:
            ball['previous'] = {k: prev[k] for k in ('state', 'center', 'origin') if k in prev}
        counts[ball['state']] += 1
        f['ball'] = ball
    report = {'states': {k: round(v/max(1, n), 3) for k, v in counts.items()}, 'frames': n, 'droppedStillUnattended': peeled+len(dropped), 'spareThings': spares,
              'peaksOnOverlays': on_overlay, 'overlayCells': len(overlay), 'heldFrames': held_frames}
    if geometry is not None and FLIGHTS:
        report['air'] = dict(air, flights=len(flights), tied=sum(1 for f in flights if f['anchors']),
                             inAirFrames=sum(1 for f in frames if f['ball'].get('height') is not None))
    return report


def in_the_air(peaks, times, T, breaks, players, W, H, geometry):
    """Where the ball can be and the ball in the air (FLIGHTS): the peaks the match ball cannot be at any height left out,
    the flights among the rest found (ball_flight.find), the peaks only the ball in the air can be marked unless a
    flight's (left out when AIR_ONLY_COST is None). Returns (peaks, flights, flight_of: per frame {(x, y): flight},
    air_only: per frame {(x, y)}, counts)."""
    kept, air_only, impossible = [], [], 0
    for i, pk in enumerate(peaks):
        cam = geometry.cameras[i] if i < len(geometry.cameras) else None
        if cam is None or not pk:
            kept.append(list(pk))
            air_only.append(set())
            continue
        miss, lift = cam.outside(np.array([q[:2] for q in pk], np.float64), geometry.size)
        keep, high = [], set()
        for q, m, lf in zip(pk, miss, lift):
            if m > MISS_M:
                impossible += 1
                continue
            if lf > LIFT_M:
                high.add((q[0], q[1]))
            keep.append(q)
        kept.append(keep)
        air_only.append(high)
    found = ball_flight.find(kept, times, T, breaks, geometry, floor=NODE_FLOOR, scale=H/1080,
                             at_feet=lambda f, x, y: lower_body(players[f] or [], x, y, W, H) is not None)
    flight_of = [{} for _ in peaks]
    for fid, fl in enumerate(found):
        for f, k in fl['members'].items():
            flight_of[f][(kept[f][k][0], kept[f][k][1])] = fid
    out, lone, count = [], [], 0
    for i, pk in enumerate(kept):
        alone = {(q[0], q[1]) for q in pk if (q[0], q[1]) in air_only[i] and (q[0], q[1]) not in flight_of[i]}
        out.append([q for q in pk if (q[0], q[1]) not in alone] if AIR_ONLY_COST is None else list(pk))
        lone.append(alone)
        count += len(alone)
    return out, found, flight_of, lone, {'impossiblePeaks': impossible, 'airOnlyPeaks': count}


def _flight_pixel(flight, t, camera):
    """Where the flight is seen at time t by the frame's camera, or None (no camera, or behind it)."""
    if camera is None:
        return None
    q, front = ball_flight.pictures(flight, [t], [camera])
    if not front[0]:
        return None
    return float(q[0, 0]), float(q[0, 1])


def airborne(ball, found, fid, t, geometry, i):
    """A shown ball that is in a flight: its height, the pitch point under it (the sight line's meeting with the grass
    kept as pitchProjected), its speed, velocity along the pitch and where the flight takes it (forecast)."""
    flight = found['flight']
    (x, y, h), (vx, vy, vz) = (a[0] for a in flight.state([t]))
    L, Wd = geometry.size
    tied = bool(found['anchors'])
    if ball.get('pitch') is not None:
        ball['pitchProjected'] = ball['pitch']
    ball['pitch'] = [round(float(x)/L, 4), round(float(y)/Wd, 4)]
    ball['height'] = round(max(0.0, float(h)), 2)
    conf = geometry.confidence[i] if i < len(geometry.confidence) and geometry.confidence[i] is not None else .5
    ball['pitchConfidence'] = round(conf*AIR_TRUST[0 if tied else 1], 3)
    sigma = AIR_SIGMA_M[0 if tied else 1]
    ball['pitchSigma'] = [sigma, sigma]
    speed = math.sqrt(vx*vx+vy*vy+vz*vz)
    ball['speed'] = round(speed, 2)
    if ball.get('observed'):
        ball['motion'] = 'STATIONARY' if speed < 1.0 else 'ROLLING' if speed < 8.0 else 'FAST'
    ball['flight'] = {'id': fid, 'tied': tied, 'rms': round(float(flight.rms or 0.0), 2)}
    ball['pitchVelocity'] = [round(float(vx), 2), round(float(vy), 2)]
    ball['heading'] = round(math.degrees(math.atan2(vy, vx)), 1)
    _, landing = flight.grounded(limit=FORECAST_S+.5)
    ahead = t+FORECAST_S if landing is None else min(t+FORECAST_S, max(t, landing))
    fx, fy, _ = flight.at([ahead])[0]
    ball['forecast'] = {'seconds': round(ahead-t, 2), 'pitch': [round(min(1.05, max(-.05, fx/L)), 4), round(min(1.05, max(-.05, fy/Wd)), 4)],
                        'model': 'flight'}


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


def _stretches(path):
    """The path's runs of linked sightings: [[frame index, ...], ...]."""
    out, cur = [], []
    for i in range(len(path)):
        if path[i] is None:
            continue
        link = path[i][1]
        if link is None or not cur or link['from'] != cur[-1]:
            if cur:
                out.append(cur)
            cur = []
        cur.append(i)
    if cur:
        out.append(cur)
    return out


def _moves(path, st, T, Tinv, people, H, times=None, span=None):
    """Metres the stretch `st` of the path moves (camera-compensated, at the first sighting's depth): the farthest it
    gets from its first sighting or, with `times`, between any two sightings at most `span` seconds apart (MOVE_SPAN_S:
    what the camera's drift cannot fake)."""
    i0 = st[0]
    (x0, y0, _), _ = path[i0]
    pxm0 = max(_pixels_per_metre(people[i0] or [], y0, H), 1e-3)
    far = 0.0
    if times is None:
        for j in st[1:]:
            (x, y, _), _ = path[j]
            qx, qy = _apply(T[i0] @ Tinv[j], x, y)
            far = max(far, math.hypot(qx-x0, qy-y0)/pxm0)
        return far
    span = MOVE_SPAN_S if span is None else span
    k = 0
    step = max(1, len(st)//200)                      # a long stretch: every few sightings are enough
    for n in range(0, len(st), step):
        j = st[n]
        while times[j]-times[st[k]] > span:
            k += 1
        i = st[k]
        if i == j:
            continue
        (xa, ya, _), _ = path[i]
        (xb, yb, _), _ = path[j]
        qx, qy = _apply(T[i] @ Tinv[j], xb, yb)
        far = max(far, math.hypot(qx-xa, qy-ya)/pxm0)
        if far >= 2*STILL_M:
            break
    return far


def still_things(peaks, times, T, Tinv, people, H):
    """Things that lie still: peaks (from NODE_FLOOR) chained from frame to frame at one place of the ground.
    [{'at': {frame index: (x, y)}, 'first': (i, x, y), 'last': (i, x, y), 'pxm'}], see STILL_THING_S."""
    chains, active = [], []
    for i, pk in enumerate(peaks):
        active = [c for c in active if times[i]-times[c['last'][0]] <= STILL_GAP_S]
        for x, y, p in pk:
            if p < NODE_FLOOR:
                continue
            best = None
            for c in active:
                j, cx, cy = c['last']
                if j == i:
                    continue
                qx, qy = _apply(T[i] @ Tinv[j], cx, cy)
                d = math.hypot(qx-x, qy-y)
                if d <= c['reach'] and (best is None or d < best[0]):
                    best = (d, c)
            if best is not None:
                c = best[1]
                f0, x0, y0 = c['first']
                qx, qy = _apply(T[f0] @ Tinv[i], x, y)
                if math.hypot(qx-x0, qy-y0) <= STILL_M*c['pxm']:
                    c['last'] = (i, x, y)
                    c['at'][i] = (x, y)
                    continue
            pxm = _pixels_per_metre(people[i] or [], y, H)
            c = {'first': (i, x, y), 'last': (i, x, y), 'at': {i: (x, y)}, 'reach': max(3.0, .3*pxm), 'pxm': pxm}
            chains.append(c)
            active.append(c)
    return [c for c in chains if times[c['last'][0]]-times[c['first'][0]] >= STILL_THING_S and len(c['at']) >= 8]


def _thing_at(c, i, T, Tinv):
    """Where the still thing is in frame i (its sighting there, else its nearest sighting carried by the camera)."""
    if i in c['at']:
        return c['at'][i]
    j = min(c['at'], key=lambda k: abs(k-i))
    return _apply(T[i] @ Tinv[j], *c['at'][j])


def _in_play(path, st, T, Tinv, people, players, times, W, H):
    """A stretch of the path that is a ball in play beyond doubt: see FREE_SCORE."""
    if len(st) < FREE_SIGHTINGS or sum(path[i][0][2] for i in st)/len(st) < FREE_SCORE:
        return False
    free, played = 0, False
    lo = hi = 0
    for n, i in enumerate(st):
        x, y, _ = path[i][0]
        ppl = people[i] or []
        pxm = _pixels_per_metre(ppl, y, H)
        if not played:
            d = nearest_player_m(players[i] or [], x, y, W, H, pxm)
            played = d is not None and d <= APPEAR_REACH_M
        if any(q['box'][0]*W <= x <= (q['box'][0]+q['box'][2])*W and q['box'][1]*H <= y <= (q['box'][1]+q['box'][3])*H for q in ppl):
            continue
        d = nearest_player_m(ppl, x, y, W, H, pxm)
        if d is not None and d < FREE_M:
            continue
        while times[i]-times[st[lo]] > FREE_SPAN_S:      # the sightings FREE_SPAN_S before and after this one
            lo += 1
        hi = max(hi, n)
        while hi+1 < len(st) and times[st[hi+1]]-times[i] <= FREE_SPAN_S:
            hi += 1
        a, b = st[lo], st[hi]
        if a == b:
            continue
        qx, qy = _apply(T[a] @ Tinv[b], path[b][0][0], path[b][0][1])
        if math.hypot(qx-path[a][0][0], qy-path[a][0][1])/max(pxm, 1e-3)/max(1e-6, times[b]-times[a]) >= FREE_SPEED:
            free += 1
    return played and free >= FREE_SIGHTINGS


def spare_things(things, path, T, Tinv, people, players, times, W, H):
    """The still things that lay there while the path followed a ball in play elsewhere: not the match ball."""
    moving = set()
    for st in _stretches(path):
        if _in_play(path, st, T, Tinv, people, players, times, W, H):
            moving.update(st)
    out = []
    for c in things:
        own = c['at']
        at_player = 0
        for i, (x, y) in own.items():
            d = nearest_player_m(players[i] or [], x, y, W, H, c['pxm'])
            at_player += d is not None and d <= APPEAR_REACH_M
        if at_player >= .5*len(own):
            continue                             # a player stays at it (a ball dribbled slowly, a ball at a taker's feet): not a spare thing
        elsewhere = 0
        for i in range(c['first'][0], c['last'][0]+1):
            if i not in moving:
                continue
            x, y = path[i][0][:2]
            if i in own and abs(own[i][0]-x) < 1e-6 and abs(own[i][1]-y) < 1e-6:
                continue                         # the path is on the thing itself (a ball that rolled there and stopped)
            tx, ty = _thing_at(c, i, T, Tinv)
            if math.hypot(tx-x, ty-y) > SPARE_APART_M*c['pxm']:
                elsewhere += 1
                if elsewhere >= SPARE_SIGHTINGS:
                    out.append(c)
                    break
    return out


def still_unattended(path, T, Tinv, people, W, H, players=None, things=(), times=None):
    """(frames, things): the frames of the stretches of `path` (runs of linked sightings) that never move more than
    STILL_M (camera-compensated, at the first sighting's depth; with `times`: within any MOVE_SPAN_S), never have a
    player's feet within APPEAR_REACH_M
    (players: the people who count, default all) and do not begin within EDGE_PX of the picture's edge; where the stretch
    lies on a still thing (still_things), the thing's whole life is looked at instead of the stretch, and the thing is
    returned too."""
    who = players or people
    index = {}
    for c in things:
        for i, (x, y) in c['at'].items():
            index[(i, round(x, 3), round(y, 3))] = c
    out, gone = [], []
    for st in _stretches(path):
        if _moves(path, st, T, Tinv, people, H, times) >= STILL_M:
            continue
        i0 = st[0]
        (x0, y0, _), _ = path[i0]
        thing = index.get((i0, round(x0, 3), round(y0, 3)))
        places = sorted(thing['at'].items()) if thing is not None else [(j, path[j][0][:2]) for j in st]
        fx, fy = places[0][1]
        if min(fx, fy, W-1-fx, H-1-fy) <= EDGE_PX:
            continue
        attended = False
        for j, (x, y) in places:
            d = nearest_player_m(who[j] or [], x, y, W, H, _pixels_per_metre(people[j] or [], y, H))   # by distance alone: a person without a track id attends too
            if d is not None and d <= APPEAR_REACH_M:
                attended = True
                break
        if not attended:
            out += st
            if thing is not None and not any(thing is g for g in gone):
                gone.append(thing)
    return out, gone
