"""Calibration discovery: pitch anchors for every segment of a match, found automatically before tracking and kept only
when the one camera the match is filmed from vouches for them.

Why: a segment run without a keyframe within 15 s anchors its pitch on the first tick the automatic midfield route
passes, for good. On CAN-ISL's high tactical camera that tick came from a partial arc of the centre circle (436.6 s:
focal 330 px, camera 3.4 m high, the centre spot 21 m off) and the wrong pitch held at MEDIUM all segment; taking the
first passing anchor of each of the match's 33 segments puts at least 4 of them 14-21 m off. Hand keyframes fix it (3
gave HIGH within ~1 m), but a 90-minute match would need 35-60 of them.

The stage (solve_chunk, run by the scheduler's workers on the CPU): sampled frames, STEP_S apart and never across a
period, are each solved with the tracker's keyless route (pitch.PitchDetector.analyze -> pitch.find_circle on the grass
-> midfield.touchline_candidates -> midfield.solve(allow_pinhole=True)), without people (no detector), and every anchor's
homography is decomposed into a camera (camera_of: square pixels, the principal point at the image centre); sampled
frames GAPS apart are registered to each other by SIFT (nothing masked: matches that stay put while the scene moves are
burned-in overlays and are dropped). discover() keeps an anchor only when all three hold:

  1. Its camera is the match's. A stadium camera pans and zooms about one place, so every correct anchor decomposes to
     the same ground position and height; the consensus is the trimmed median of the pinhole anchors' cameras, and an
     anchor passes within POS_TOL_M (ground) and HEIGHT_TOL_M of it. On CAN-ISL (96.5 min at 2 s, every anchor measured
     against 9 hand keyframes carried to its frame by SIFT registration) the anchors more than 3 m off (8.7%) all had
     their camera 20.4 m or more from the consensus (5th percentile 37 m), the correct ones at most 4.8 m (95th
     percentile), and every anchor closer than 20 m was within 2.35 m.
  2. A neighbour agrees: a sampled frame GAPS away whose own anchor, carried into this frame by their registration,
     lies within AGREE_M (median over the visible pitch, registration._disagreement). Not safe alone: wrong solutions
     repeat on consecutive frames (the same partial arc) and agree with each other.
  3. Observability MIN_OBS or more (midfield's score). The amateur pole camera and the Veo give nothing above .58.

Measured with this module (CAN-ISL's two halves, 10-2854 s and 2885-5791.6 s: 2876 sampled frames, 1722 anchors; the
broadcast's 5 min: 152 frames, 119 anchors), against that reference (it agrees with a second truth view to .21 m
median): of all anchors 144 of 1679 measured (8.6%; the broadcast 9 of 97) are more than 3 m off; the camera rule
alone leaves none (largest error 1.20 m), the neighbour rule alone 18 (1.2%). With all three CAN-ISL keeps 1259 anchors,
2-49 per segment: none of the 1243 measured more than 1.5 m off (median .26 m, p99 .58, max .92); the broadcast keeps 93
(76 measured: median .26, max .97). Further from the circle the error grows: the 90th percentile over a frame's
visible pitch has a median of .49 m but reached 2.35 m on wide views (a penalty box 45 m from the circle).

The keyframes are placed for reach. A segment run given a keyframe turns its automatic calibration off
(pipeline.auto_landmarks), and the keyframe's calibration carries only so far without other evidence: its confidence
fell under registration.MIN_POSITION 26.7 s before a lone keyframe in each of CAN-ISL's segments 20, 23 and 30 (the
06:21 match), whose first halves stayed uncalibrated although they were plain wide views. So each pick is the kept
anchor that brings the most of the segment's still unreached seconds within REACH_S of a keyframe (a user keyframe
reaches too; the better score on a tie), MIN_GAP_S from the others, up to PER_SEGMENT, none within MANUAL_REACH_S of a
user keyframe (the user's wins). Each is fused with the kept neighbours that agree with it (FUSE_MIN homographies at
least: the anchor and two others carried into its frame, the per-point median of their ground positions over an image
grid, refitted as one homography; only agreeing ones, so that a wrong registration never takes part), which cut the
frames whose 90th percentile exceeded 1.5 m from 8 to 1 in the research; a kept anchor that cannot be fused is taken
as it is only for the seconds no fused one reaches. The first rule (one keyframe per third of a segment, 40 s apart,
the best observability first: 86 keyframes on CAN-ISL, 82 measured: median .24 m, p90 .35, max .51) left 9.1% of the
match's owned frames uncalibrated, 309 s of it in spans with kept anchors inside. This one gives CAN-ISL 141
keyframes (136 measured: median .25 m, max .77, the 90th percentile over the frame 1.27 m at worst); three of its
segments run again with them were calibrated over 100%, 100% and 72% of their owned frames instead of 50%, 86% and
49%, with 3.4% of the calibrated reference samples more than 1.5 m off instead of 4.9% (none over 3 m). A keyframe's
points are the landmarks the homography puts inside the image, in the server's calibration-keyframe format; its time
is the decoder's own timestamp of the frame (the pipeline applies a keyframe within .12 s of a frame's stamp).

Refused, with no keyframe at all, when the pinhole anchors do not agree on one camera (CONSENSUS_SHARE of them within
the tolerances: CAN-ISL .86, the broadcast .87; a moving or a multi-camera production splits them; from PAINT_SHARE up
the paint may confirm the camera's place instead, _paint_confirms) or no kept anchor reaches MIN_OBS and the
low-observability tier below keeps none either: the plain reason tells the user to add keyframes.

The low-observability tier (tier 'low-observability' in the index), for footage whose anchors never reach MIN_OBS at
all (a Veo: observability .20-.58, median .29, so rule 3 refused every one of its 523 anchors): when the camera
consensus is LOW_OBS_SHARE or more, an anchor is kept with the camera rule tightened to LOW_POS_TOL_M / LOW_HEIGHT_TOL_M,
a neighbour that agrees (rule 2 as above) and LOW_MIN_OBS. Measured on the user's Veo match (97.5 min, 2632 sampled
frames, consensus share .916, the anchors' cameras .87 m from it at the median) against 6 hand keyframes carried to each
anchor's frame by SIFT registration (the method above): the 15 kept anchors within 25 s of a keyframe were .22-1.94 m
off (median .81 m, the 90th percentile over the frame 2.77 m at worst; the keyframes themselves fit their landmarks to
.13-.63 m rms); the 5 it refused were 1.39-7.86 m off (no agreeing neighbour; two of them with their camera 8-13 m
out), while the run's own per-segment calibration at the 6 keyframes was 1.6-26.2 m off (median 4.2 m). It keeps 399
of the 523 anchors and reaches 68% of the match's seconds within REACH_S. It never applies where an anchor reaches
MIN_OBS (CAN-ISL and the broadcast keep theirs by the rules above: their results do not change).
A lone anchor (no sampled frame next to it solved, so no neighbour can agree) is kept in this tier too when its camera
is within LONE_POS_TOL_M / LONE_HEIGHT_TOL_M of the consensus; it is never fused, so _choose takes it only for the
seconds no other keyframe reaches. On the Veo match the kick-off after the 4th goal (80:46) had no kept anchor at all
(the camera looked straight down the halfway line: 'the view is symmetric about the halfway line', 'observability 0')
but a lone one at 80:59, its camera .01 m from the consensus. The 9 lone anchors farther than REACH_S from every
keyframe, each registered directly (SIFT, the checks above) to every user keyframe whose view overlaps it, however
far apart in time (the camera and the stands do not move: 80:59 registered to 19:48, 0.42 px), were .26-2.04 m off
(80:59 .29-.48 m); the two measured lone anchors 5-13 m from the consensus 2.6 and 7.9 m.

Cost (one process, OpenCV single-threaded as in a GPU worker, the machine shared with other runs): .37 s per sampled
frame with its registrations (.27 s with OpenCV's own threads, as in a light worker): CAN-ISL's 2876 frames are 18 min
of CPU, 6.4 min of wall time on 4 workers.

Not claimed: the far end of wide views (above), cameras that move (a Veo is fixed but its lens is not rectilinear), and
any accuracy finer than the ~.2-.3 m of the hand keyframes the numbers were measured against.
"""
import math

import cv2
import numpy as np

from soccer import calibration as keyframe_solver, field, midfield, registration
from soccer.geometry import clip_unit, polygon_area
from soccer.pitch import PitchDetector, find_circle

VERSION = 'discovery-1'
STEP_S = 2.0           # seconds between sampled frames: 1 per 5 s found 40% of the anchors (18 kept per segment, 1 segment
                       # under 3 with the observability floor) at the same accuracy
GAPS = (1, 2, 3)       # sampled frames apart that are registered (2-6 s at STEP_S): the neighbours the rules and the fusion use
CHUNK = 48             # sampled frames a discovery job owns (~96 s of video, ~18 s of CPU)
POS_TOL_M = 6.0        # an anchor's camera ground position this close to the match's (good <= 4.8 m p95, false >= 20.4 m)
HEIGHT_TOL_M = 2.5     # ... and its height (good <= 1.45 m p95)
AGREE_M = 1.0          # a neighbour's carried anchor within this (median metres over the frame) agrees (good: .05 m median)
MIN_OBS = .6           # midfield's observability an anchor needs (false ones .21-.40; amateur and Veo <= .58)
CONSENSUS_SHARE = .6   # pinhole anchors within the tolerances of the consensus, at least (CAN-ISL .86, broadcast .87) ...
PAINT_SHARE = .4       # ... or this many when the paint confirms the camera's place (_paint_confirms; a 360p copy .557)
LOW_OBS_SHARE = .85    # the low-observability tier (no anchor reaches MIN_OBS): the consensus share it needs (the Veo .916)
LOW_POS_TOL_M, LOW_HEIGHT_TOL_M = 4.0, 1.5   # ... its camera rule, tighter than POS_TOL_M / HEIGHT_TOL_M (Veo anchors .87 m
                       # from the consensus at the median, 2.11 m at the 75th percentile; it costs 5 of 404 there)
LOW_MIN_OBS = .2       # ... and the observability it still needs (the Veo's lowest anchor .202)
LONE_POS_TOL_M, LONE_HEIGHT_TOL_M = 1.0, .3   # ... and the camera rule of an anchor no neighbour agrees with
REACH_S = 25.0         # seconds a keyframe's calibration is counted to carry each way (measured 26.7 s back, above)
PER_SEGMENT = 6        # synthetic keyframes per segment at most (a 186 s segment needs 4 at REACH_S)
MIN_GAP_S = 20.0       # ... at least this far apart
MANUAL_REACH_S = 15.0  # a synthetic keyframe this close to a user keyframe is dropped (pipeline.ROLL_SECONDS)
MIN_PINHOLE = 5        # pinhole anchors needed to look for a consensus at all
TRIM_POS_M, TRIM_HEIGHT_M = 8.0, 4.0   # the consensus median is re-taken over the anchors this close to it (3 times)
FUSE_MIN = 3           # homographies a keyframe is fused from (the anchor and 2 agreeing kept neighbours)
PAIR_OVERLAP = .3      # share of a frame its registered neighbour must cover to be compared with it
MARGIN_PX = 8.0        # a keyframe's landmarks lie at least this far inside the image
MIN_POINTS = 4
WORK_W = 960           # registration width (camera.WORK_W)
FEATURES = 2500        # SIFT features per frame (camera.REGISTER_FEATURES)
RATIO = .75            # Lowe ratio
MIN_INLIERS = 80
RANSAC_PX = 2.0        # at WORK_W
MAX_RMS_PX = 2.5       # at WORK_W
STILL_PX, MOVING_PX = .75, 4.0   # WORK_W px: matches that stay put while the median one moves are burned-in overlays (score,
                       # clock, logos); nothing is masked: a broadcast frame's texture is mostly the stands at the top, and
                       # masking the top quarter (camera.CameraMotion's convention) left 7 of 114 broadcast pairs registered;
                       # unmasked: 309 of 309, and CAN-ISL 4135 of 4138
GRAB_LIMIT = 250       # frames: a sample this close after the last one is reached by decoding forward, not by seeking


def _json(v):
    if isinstance(v, dict):
        return {str(k): _json(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_json(x) for x in v]
    if isinstance(v, np.ndarray):
        return _json(v.tolist())
    if isinstance(v, (np.floating, float)):
        v = float(v)
        return v if math.isfinite(v) else None
    if isinstance(v, (np.integer, np.bool_)):
        return v.item()
    return v


# ---------- sampling ----------
def sample(periods, fps, step_s=STEP_S):
    """Sorted unique frame indices STEP_S apart inside each period ((frame0, frame1) half-open), from its first frame."""
    out = set()
    step = float(step_s)*float(fps)
    for f0, f1 in periods:
        f0, f1 = int(f0), int(f1)
        k = 0
        while True:
            index = f0+int(round(k*step))
            if index >= f1:
                break
            out.add(index)
            k += 1
    return sorted(out)


def _runs(indices, periods):
    """The indices split into their periods (each run sorted); without periods, split where the spacing jumps (more than
    1.5 times the median spacing: a break cut out of the samples)."""
    indices = sorted(int(i) for i in indices)
    if periods:
        runs = [[i for i in indices if int(f0) <= i < int(f1)] for f0, f1 in periods]
        return [r for r in runs if r]
    if len(indices) < 3:
        return [indices] if indices else []
    gaps = np.diff(indices)
    limit = 1.5*float(np.median(gaps))
    runs, current = [], [indices[0]]
    for i, g in zip(indices[1:], gaps):
        if g > limit:
            runs.append(current)
            current = []
        current.append(i)
    return runs+[current]


def chunks(indices, size=CHUNK, gaps=GAPS, periods=None):
    """Discovery jobs: contiguous runs of `size` sampled frames, each followed by the next max(gaps) frames of its period
    as look-ahead (registered to, never solved). A chunk owns its first `size` frames (all of them in the last chunk of a
    period, which is never longer than `size`), so every pair (i, i+g) within a period is computed exactly once, by the
    chunk owning i, and no pair crosses a period. Pass the periods ((frame0, frame1)) whenever there is more than one."""
    look = max(gaps) if gaps else 0
    out = []
    for run in _runs(indices, periods):
        for s in range(0, len(run), size):
            out.append(run[s:s+size+look])
    return out


def chunk_pairs(indices, size=CHUNK, gaps=GAPS):
    """The (first, second) position pairs a chunk computes: first among its owned frames, second up to max(gaps) later."""
    own = min(len(indices), size)
    return [(p, p+g) for p in range(own) for g in gaps if p+g < len(indices)]


# ---------- one frame ----------
def camera_of(H, width, height):
    """The pinhole camera of a world -> pixel homography with square pixels and the principal point at the image centre:
    (focal px, (x, y) ground position in pitch metres, height m), or None when no such camera explains it. The focal
    length is the least-squares solution of r1 . r2 = 0 and |r1| = |r2|."""
    H = field.orient(np.asarray(H, np.float64), width, height)
    if H is None:
        return None
    K0 = np.array([[1.0, 0, width/2], [0, 1.0, height/2], [0, 0, 1.0]])
    A = np.linalg.inv(K0) @ H
    h1, h2 = A[:, 0], A[:, 1]
    a1, b1 = h1[0]*h2[0]+h1[1]*h2[1], h1[2]*h2[2]
    a2, b2 = h1[0]**2+h1[1]**2-h2[0]**2-h2[1]**2, h1[2]**2-h2[2]**2
    w = -(a1*b1+a2*b2)/max(a1*a1+a2*a2, 1e-30)   # 1/f^2
    if not w > 0 or not math.isfinite(w):
        return None
    f = 1/math.sqrt(w)
    M = np.diag([1/f, 1/f, 1.0]) @ A
    M = M/((np.linalg.norm(M[:, 0])+np.linalg.norm(M[:, 1]))/2)
    r1, r2 = M[:, 0]/np.linalg.norm(M[:, 0]), M[:, 1]/np.linalg.norm(M[:, 1])
    R = np.c_[r1, r2, np.cross(r1, r2)]
    C = -R.T @ M[:, 2]
    if not np.isfinite(C).all():
        return None
    return float(f), (float(C[0]), float(C[1])), float(abs(C[2]))


def solve_frame(frame, stamp, size=None):
    """The keyless midfield anchor of one frame (no people: the stage runs no detector), as a JSON-able row."""
    size = size or field.PitchSize()
    Hh, W = frame.shape[:2]
    det = PitchDetector()
    model = det.analyze(frame, stamp)
    row = {'time': round(float(stamp), 6), 'ok': False}
    circle, halfway = find_circle(det.masks, model, on_grass=True) if model.reliable else (None, None)
    if circle is None:
        row['reason'] = 'no centre circle on the grass'
        return row
    ellipse = midfield.ellipse_from_points([(x*W, y*Hh) for x, y in circle['points']])
    if ellipse is None:
        row['reason'] = 'the circle paint does not fit an ellipse'
        return row
    try:
        result = midfield.solve(circle, halfway, midfield.touchline_candidates(model, ellipse, W, Hh), W, Hh, size, det.masks,
                                allow_pinhole=True, people=[], markings=model.markings)
    except (ValueError, ArithmeticError, np.linalg.LinAlgError, cv2.error) as error:
        result = {'reason': f'{type(error).__name__}: {error}'}
    row['coverage'] = circle['coverage']
    if 'H' not in result:
        row['reason'] = result.get('reason', 'refused')
        return row
    d = result['details']
    row.update(ok=True, H=np.asarray(result['H']).tolist(), observability=round(float(result['observability']), 4),
               cap=float(result.get('cap') or 0.0), route=d.get('route'), confirmed=list(d.get('confirmed') or []),
               focal=d.get('focalPx'), ellipseRatio=d.get('ellipseRatio'), sigmaFar=d.get('sigmaFarMetres'))
    cam = camera_of(result['H'], W, Hh)
    if cam is not None:
        row['camera'] = {'focal': round(cam[0], 1), 'position': [round(cam[1][0], 2), round(cam[1][1], 2)], 'height': round(cam[2], 2)}
    return _json(row)


# ---------- registration ----------
def _sift():
    return cv2.SIFT_create(nfeatures=FEATURES)


def features(frame, sift=None):
    """SIFT keypoints (WORK_W pixels) and descriptors of a frame, or (None, None)."""
    scale = WORK_W/frame.shape[1]
    gray = cv2.cvtColor(cv2.resize(frame, (WORK_W, int(round(frame.shape[0]*scale))), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    kp, des = (sift or _sift()).detectAndCompute(gray, None)
    if des is None or len(kp) < MIN_INLIERS:
        return None, None
    return np.float32([k.pt for k in kp]), des


def match(fa, fb, width, height):
    """The homography taking frame a's pixels to frame b's (full resolution), with inliers, rms (WORK_W px) and overlap
    (share of frame b that frame a covers), or None."""
    (pa, da), (pb, db) = fa, fb
    if da is None or db is None:
        return None
    knn = cv2.BFMatcher(cv2.NORM_L2).knnMatch(da, db, k=2)
    good = [p[0] for p in knn if len(p) == 2 and p[0].distance < RATIO*p[1].distance]
    if len(good) < MIN_INLIERS:
        return None
    src, dst = pa[[g.queryIdx for g in good]], pb[[g.trainIdx for g in good]]
    moved = np.hypot(*(dst-src).T)
    if np.median(moved) > MOVING_PX:
        keep = moved > STILL_PX
        src, dst = src[keep], dst[keep]
        if len(src) < MIN_INLIERS:
            return None
    G, inl = cv2.findHomography(src, dst, cv2.RANSAC, RANSAC_PX, maxIters=4000, confidence=.999)
    if G is None or inl is None or not np.isfinite(G).all():
        return None
    inl = inl.ravel().astype(bool)
    if inl.sum() < MIN_INLIERS:
        return None
    refined, _ = cv2.findHomography(src[inl], dst[inl], 0)
    if refined is not None and np.isfinite(refined).all():
        G = refined
    proj = cv2.perspectiveTransform(src[inl].reshape(-1, 1, 2), G).reshape(-1, 2)
    rms = float(np.sqrt(np.mean(np.sum((proj-dst[inl])**2, axis=1))))
    if rms > MAX_RMS_PX:
        return None
    w, h = WORK_W, WORK_W*height/width
    corners = cv2.perspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]).reshape(-1, 1, 2), G).reshape(-1, 2)
    clipped = clip_unit([(float(x/w), float(y/h)) for x, y in corners])
    S = np.diag([WORK_W/width, WORK_W/width, 1.0])
    return {'G': np.linalg.inv(S) @ G @ S, 'inliers': int(inl.sum()), 'rms': rms, 'overlap': polygon_area(clipped) if len(clipped) >= 3 else 0.0}


def _read(capture, index, position, fps):
    """Frame `index` (frame-exact: a seek, then decoding forward) and the decoder's timestamp of it, as the pipeline reads
    them. Returns (frame or None, stamp, the index the next read returns)."""
    if position is None or not 0 <= index-position <= GRAB_LIMIT:
        capture.set(cv2.CAP_PROP_POS_FRAMES, index)
        position = index
    while position < index:
        if not capture.grab():
            return None, None, None
        position += 1
    ok, frame = capture.read()
    if not ok:
        return None, None, None
    stamp = float(capture.get(cv2.CAP_PROP_POS_MSEC))/1000
    if stamp <= 0 and index:
        stamp = index/fps
    return frame, stamp, index+1


def solve_chunk(source, indices, width, height, size=None, cancelled=None, chunk=CHUNK, gaps=GAPS):
    """One discovery job: the owned frames of a chunk (chunks()) solved one by one (rows), then the registrations of its
    pairs (chunk_pairs) that join two anchors (a look-ahead frame's anchor is not known here: its pair is made when the
    owned frame is one). `chunk` and `gaps` must be what chunks() was given (with other values the results stay right:
    frames and pairs computed twice are merged by discover). Runs inside a worker process: no thread setting and no
    process pool here. cancelled() is polled between frames. Returns {'rows', 'pairs', 'cancelled'?}."""
    indices = [int(i) for i in indices]
    own = min(len(indices), int(chunk))
    capture = cv2.VideoCapture(str(source))
    if not capture.isOpened():
        raise OSError(f'cannot open {source}')
    fps = float(capture.get(cv2.CAP_PROP_FPS)) or 25.0
    rows, feats, position = [], {}, None
    sift = _sift()
    try:
        for n, index in enumerate(indices):
            if cancelled is not None and cancelled():
                return {'rows': rows, 'pairs': [], 'cancelled': True}
            frame, stamp, position = _read(capture, index, position, fps)
            if frame is None:
                if n < own:
                    rows.append({'index': index, 'ok': False, 'reason': 'unreadable frame'})
                continue
            if frame.shape[1] != width or frame.shape[0] != height:
                frame = cv2.resize(frame, (int(width), int(height)), interpolation=cv2.INTER_AREA)
            if n < own:
                row = solve_frame(frame, stamp, size)
                row['index'] = index
                rows.append(row)
                if not row['ok']:
                    continue
            feats[index] = features(frame, sift)
    finally:
        capture.release()
    anchor = {r['index'] for r in rows if r.get('ok')}
    pairs = []
    for p, q in chunk_pairs(indices, chunk, gaps):
        a, b = indices[p], indices[q]
        if a not in anchor or (q < own and b not in anchor) or a not in feats or b not in feats:
            continue
        if cancelled is not None and cancelled():
            return {'rows': rows, 'pairs': pairs, 'cancelled': True}
        m = match(feats[a], feats[b], width, height)
        if m is None:
            pairs.append({'a': a, 'b': b, 'ok': False})
        else:
            pairs.append({'a': a, 'b': b, 'ok': True, 'G': np.asarray(m['G']).tolist(), 'inliers': m['inliers'],
                          'rms': round(m['rms'], 3), 'overlap': round(m['overlap'], 3)})
    return {'rows': rows, 'pairs': pairs}


# ---------- the match ----------
def consensus(anchors):
    """The match camera: (ground position, height, share of the pinhole anchors within POS_TOL_M / HEIGHT_TOL_M, their
    count). The median of the pinhole anchors' cameras, re-taken three times over those within TRIM_POS_M / TRIM_HEIGHT_M
    of it, so that a minority of wrong cameras does not move it. None without MIN_PINHOLE pinhole anchors.

    The anchors are the well-observed ones (MIN_OBS or more) whenever there are MIN_PINHOLE of them, else all: a wrong
    solution's camera is noise, and wrong solutions are the poorly observed ones. On BAR-RMA (LaLiga's high tactical
    camera) half of the 1145 pinhole anchors were wrong solutions with their camera low on the near touchline (observability
    median .30), and the share over all of them, .43, refused a match whose 493 well-observed anchors agree at .92 (all
    but 1 of the wrong ones are under MIN_OBS). Footage none of whose anchors reaches MIN_OBS (a Veo) keeps all of them."""
    pin = [a for a in anchors if a.get('route') == 'pinhole' and a.get('camera')]
    observed = [a for a in pin if (a.get('observability') or 0.0) >= MIN_OBS]
    if len(observed) >= MIN_PINHOLE:
        pin = observed
    if len(pin) < MIN_PINHOLE:
        return None
    P = np.array([a['camera']['position'] for a in pin], np.float64)
    h = np.array([a['camera']['height'] for a in pin], np.float64)
    centre, height = np.median(P, axis=0), float(np.median(h))
    for _ in range(3):
        near = (np.hypot(*(P-centre).T) < TRIM_POS_M) & (np.abs(h-height) < TRIM_HEIGHT_M)
        if near.sum() >= MIN_PINHOLE:
            centre, height = np.median(P[near], axis=0), float(np.median(h[near]))
    inside = (np.hypot(*(P-centre).T) <= POS_TOL_M) & (np.abs(h-height) <= HEIGHT_TOL_M)
    return (float(centre[0]), float(centre[1])), height, float(inside.mean()), len(pin)


def _camera_ok(a, centre, elevation, pos_tol=POS_TOL_M, height_tol=HEIGHT_TOL_M):
    c = a.get('camera')
    return c is not None and math.hypot(c['position'][0]-centre[0], c['position'][1]-centre[1]) <= pos_tol and abs(c['height']-elevation) <= height_tol


def _graph(pairs):
    """{(a, b): G} of the usable registrations (frame a's pixels -> frame b's)."""
    return {(int(p['a']), int(p['b'])): np.asarray(p['G'], np.float64) for p in pairs if p.get('ok') and p.get('overlap', 0) >= PAIR_OVERLAP}


def _carried(i, j, Hj, G, width, height):
    """Anchor j's homography carried into frame i, or None without a registration between them."""
    if (j, i) in G:
        return field.orient(G[(j, i)] @ Hj, width, height)
    if (i, j) in G:
        return field.orient(np.linalg.inv(G[(i, j)]) @ Hj, width, height)
    return None


def agreements(anchors, G, width, height, size=None):
    """{index: [(neighbour, metres)]}: every pair of anchors joined by a registration, compared in the later frame."""
    by = {a['index']: a for a in anchors}
    out = {}
    for (a, b) in G:
        if a in by and b in by:
            carried = _carried(b, a, np.asarray(by[a]['H'], np.float64), G, width, height)
            if carried is None:
                continue
            d = registration._disagreement(np.asarray(by[b]['H'], np.float64), carried, width, height, size)
            out.setdefault(a, []).append((b, d))
            out.setdefault(b, []).append((a, d))
    return out


def _neighbours(G):
    out = {}
    for a, b in G:
        out.setdefault(a, set()).add(b)
        out.setdefault(b, set()).add(a)
    return out


def fused(anchor, kept, G, width, height, neighbours=None):
    """The anchor fused with its kept neighbours carried into its frame (neighbours: {index: indices}, the agreeing ones
    in discover, so that a wrong registration never takes part): the per-point median of their ground positions over an
    image grid, refitted as one homography; (H, homographies used), H None with fewer than FUSE_MIN."""
    i = anchor['index']
    Hs = [np.asarray(anchor['H'], np.float64)]
    for j in sorted((neighbours if neighbours is not None else _neighbours(G)).get(i, ())):
        if j in kept:
            c = _carried(i, j, np.asarray(kept[j]['H'], np.float64), G, width, height)
            if c is not None:
                Hs.append(c)
    if len(Hs) < FUSE_MIN:
        return None, len(Hs)
    xs, ys = np.linspace(.04, .96, 12)*width, np.linspace(.3, .97, 9)*height
    grid = np.array([(x, y) for y in ys for x in xs])
    front = np.all([field.image_depth(H, grid) > 1e-9 for H in Hs], axis=0)
    if front.sum() < 8:
        return None, len(Hs)
    pts = grid[front]
    ground = np.median(np.stack([field.unproject(H, pts) for H in Hs]), axis=0)
    H, _ = cv2.findHomography(ground, pts, 0)
    if H is None or not np.isfinite(H).all():
        return None, len(Hs)
    return field.orient(H, width, height), len(Hs)


def points_of(H, width, height, size=None):
    """The landmarks a homography puts inside the image (MARGIN_PX in), normalized: a calibration keyframe's points."""
    marks = field.landmarks(size or field.PitchSize())
    names = list(marks)
    P = np.array([marks[n] for n in names], np.float64)
    front = field.depth(H, P) > 1e-9
    q = field.project(H, P)
    return [{'name': n, 'x': round(float(x/width), 6), 'y': round(float(y/height), 6)} for n, (x, y), f in zip(names, q, front)
            if f and MARGIN_PX <= x <= width-MARGIN_PX and MARGIN_PX <= y <= height-MARGIN_PX]


def _valid(points, width, height, size):
    """Would the server and the pipeline take these points (4-30 landmarks the solver accepts, standard and match size)?"""
    if not MIN_POINTS <= len(points) <= 30:
        return False
    try:
        keyframe_solver.solve(points, width, height, max_error=4.0)
        keyframe_solver.solve(points, width, height, max_error=4.0, size=size)
    except ValueError:
        return False
    return True


def _paint_confirms(out, kept, share, confirm):
    """Is a consensus too weak for the anchors alone (share under CONSENSUS_SHARE, PAINT_SHARE or more) kept on the
    paint's word? confirm(tentative index) (the scheduler's match_camera) places the camera from it on the kept anchors'
    frames at CAMERA_MIN_PRECISION or more. Its place goes in out['matchCamera'], 'paint' in out['confirmedBy']; when it
    fails, its reason in out['matchCameraNote'].

    Why: a lower resolution makes the anchors noisier, not wrong. The 360p copy of a 720p match (Barcelona's tactical
    camera, 95 min) agreed at .557 against .633 at 720p and was refused, while its consensus camera was the 720p one to
    .1 m (25.9 against 25.8 m high) and, placed on 40 of its 51 kept anchors' frames, fitted the paint at .71 (the 720p
    match .75), its fits .6 m from the anchors' own (place_verdict). A production that really cuts between cameras keeps
    its main camera's anchors only: the others fall outside the tolerances, and its other views are left to the
    per-tick fits, which find nothing to fit in them."""
    if confirm is None or share < PAINT_SHARE or not kept:
        return False
    tentative = {'camera': out['camera'], 'refused': None,
                 'keptAnchors': [[i, round(float(kept[i]['observability']), 3), int(kept[i]['agreements'])] for i in sorted(kept)]}
    found = confirm(tentative)
    if found is None or found.get('precision', 0.0) < CAMERA_MIN_PRECISION:
        out['matchCameraNote'] = tentative.get('matchCameraNote') or (
            f"the paint does not confirm a weak camera consensus (median precision {found['precision']:.2f}, "
            f'{CAMERA_MIN_PRECISION:.2f} needed)' if found is not None else 'the paint does not confirm a weak camera consensus')
        return False
    out['matchCamera'], out['confirmedBy'] = found, 'paint'
    return True


def discover(rows, pairs, segments, fps, width, height, size=None, manual=(), confirm=None):
    """The match calibration index from the discovery jobs' rows and pairs (all chunks together): the camera consensus,
    the kept anchors, up to PER_SEGMENT synthetic keyframes per segment (fullmatch.plan.Segment: inside its processed
    frames [proc0, proc1)), the user's keyframes (manual: {time, points}) winning within MANUAL_REACH_S. JSON-able.
    confirm(tentative index): the match camera from a consensus too weak for the anchors alone (_paint_confirms); without
    it such a consensus is refused, as before."""
    size = size or field.PitchSize()
    fps = float(fps)
    by = {}
    for r in rows:
        by.setdefault(int(r['index']), r)
    rows = [by[i] for i in sorted(by)]
    anchors = [dict(r, index=int(r['index'])) for r in rows if r.get('ok') and r.get('H') is not None]
    for a in anchors:
        if not a.get('camera'):
            cam = camera_of(a['H'], width, height)
            if cam is not None:
                a['camera'] = {'focal': cam[0], 'position': list(cam[1]), 'height': cam[2]}
    manual_times = sorted(float(m['time']) for m in manual or ())
    out = {'version': VERSION, 'step': STEP_S, 'sampled': len(rows), 'anchors': len(anchors), 'kept': 0, 'camera': None, 'refused': None,
           'rules': {'posTolM': POS_TOL_M, 'heightTolM': HEIGHT_TOL_M, 'agreeM': AGREE_M, 'minObs': MIN_OBS, 'consensusShare': CONSENSUS_SHARE,
                     'manualReachS': MANUAL_REACH_S, 'perSegment': PER_SEGMENT, 'minGapS': MIN_GAP_S, 'reachS': REACH_S},
           'keyframes': [], 'segments': [], 'uncovered': [], 'keptAnchors': []}
    tier = None
    found = consensus(anchors)
    kept, G, agree = {}, {}, {}
    if found is None:
        out['refused'] = (f'Too few automatic anchors to find the camera ({len(anchors)} in {len(rows)} sampled frames): '
                          'add calibration keyframes.')
    else:
        centre, elevation, share, n_pin = found
        out['camera'] = {'position': [round(centre[0], 2), round(centre[1], 2)], 'height': round(elevation, 2), 'share': round(share, 3), 'pinhole': n_pin}
        G = _graph(pairs)
        agree = agreements(anchors, G, width, height, size)
        for a in anchors:
            a['agreements'] = sum(1 for _, d in agree.get(a['index'], ()) if d <= AGREE_M)
            if _camera_ok(a, centre, elevation) and a['agreements'] >= 1 and a['observability'] >= MIN_OBS:
                kept[a['index']] = a
        best = max((a['observability'] for a in anchors if _camera_ok(a, centre, elevation)), default=0.0)
        tier = 'normal' if kept else None
        if not kept and best < MIN_OBS and share >= LOW_OBS_SHARE:   # footage whose anchors never reach MIN_OBS (a Veo)
            solved = [bool(r.get('ok') and r.get('H') is not None) for r in rows]
            position = {int(r['index']): k for k, r in enumerate(rows)}
            reach = max(GAPS)
            for a in anchors:
                # lone: none of the sampled frames next to it (up to max(GAPS) each way) solved, so no neighbour could agree
                # (a neighbour that solved and disagrees, or one its registration missed, is no reason to keep it)
                k = position[a['index']]
                lone = not any(solved[j] for j in range(max(0, k-reach), min(len(rows), k+reach+1)) if j != k)
                if _camera_ok(a, centre, elevation, LOW_POS_TOL_M, LOW_HEIGHT_TOL_M) and a['observability'] >= LOW_MIN_OBS and \
                        (a['agreements'] >= 1 or (lone and _camera_ok(a, centre, elevation, LONE_POS_TOL_M, LONE_HEIGHT_TOL_M))):
                    kept[a['index']] = a
            if kept:
                tier = 'low-observability'
                out['rules'].update(lowObsShare=LOW_OBS_SHARE, lowPosTolM=LOW_POS_TOL_M, lowHeightTolM=LOW_HEIGHT_TOL_M, lowMinObs=LOW_MIN_OBS,
                                    lonePosTolM=LONE_POS_TOL_M, loneHeightTolM=LONE_HEIGHT_TOL_M)
                out['lone'] = sum(1 for a in kept.values() if a['agreements'] == 0)
        if share < CONSENSUS_SHARE and not _paint_confirms(out, kept, share, confirm):
            out['refused'] = (f'The automatic anchors do not agree on one camera (only {share:.0%} of them within {POS_TOL_M:.0f} m and '
                              f'{HEIGHT_TOL_M} m of the most common position): not one fixed camera, or the automatic calibration '
                              'fails on this footage. Add calibration keyframes.')
        elif not kept and best < MIN_OBS:
            out['refused'] = (f'No automatic anchor is constrained well enough (best observability {best:.2f}, {MIN_OBS:.2f} needed): '
                              'add calibration keyframes.')
        elif not kept:
            out['refused'] = ('No automatic anchor is confirmed by a neighbouring frame (the sampled frames could not be registered '
                              'to each other): add calibration keyframes.')
    out['kept'] = len(kept) if out['refused'] is None else 0
    if out['refused'] is None:   # the record: [frame, observability, agreeing neighbours] of every kept anchor
        out['keptAnchors'] = [[i, round(float(kept[i]['observability']), 3), int(kept[i]['agreements'])] for i in sorted(kept)]
        if tier == 'low-observability':   # only then: an index the rules above make is written exactly as before
            out['tier'] = tier
    neighbours = {i: {j for j, d in agree.get(i, ()) if d <= AGREE_M} for i in kept}   # fused: the agreeing kept neighbours
    chosen = {}
    for s in segments:
        lo, hi = s.proc0/fps, s.proc1/fps
        entry = {'index': s.index, 'sampled': sum(1 for r in rows if s.proc0 <= r['index'] < s.proc1),
                 'anchors': sum(1 for a in anchors if s.proc0 <= a['index'] < s.proc1),
                 'kept': sum(1 for i in kept if s.proc0 <= i < s.proc1), 'keyframes': [], 'frames': [],
                 'manual': [t for t in manual_times if lo-MANUAL_REACH_S <= t <= hi+MANUAL_REACH_S]}
        if out['refused'] is None:
            for k in _choose(s, kept, G, neighbours, width, height, size, fps, manual_times):
                chosen.setdefault(k['frame'], k)
                entry['keyframes'].append(k['time'])
                entry['frames'].append(k['frame'])
        if not entry['keyframes'] and not entry['manual']:
            out['uncovered'].append(s.index)
        out['segments'].append(entry)
    out['keyframes'] = [chosen[f] for f in sorted(chosen)]
    return _json(out)


def _choose(segment, kept, G, neighbours, width, height, size, fps, manual_times):
    """Up to PER_SEGMENT keyframes inside the segment's processed frames, placed for reach: each the kept anchor that
    brings the most still unreached seconds of the segment within REACH_S of a keyframe (user keyframes reach too), the
    better score on a tie, MIN_GAP_S from the others, none within MANUAL_REACH_S of a user keyframe. Fused ones first;
    then kept anchors that cannot be fused (too few agreeing neighbours: CAN-ISL 4079-4256 s, set pieces at one goal, 2
    kept anchors 12 s apart) as they are, for what the fused ones leave unreached (fusedAnchors 1; kept anchors measured
    .92 m at worst)."""
    cands = [a for i, a in kept.items() if segment.proc0 <= i < segment.proc1
             and all(abs(a['time']-t) > MANUAL_REACH_S for t in manual_times)]
    score = lambda a: a['observability']*min(1.0, .5+.25*a['agreements'])
    grid = np.arange(segment.proc0, segment.proc1, max(1.0, float(fps)))/float(fps)   # the segment's seconds
    reached = np.zeros(len(grid), bool)
    for t in manual_times:   # the user keyframes this run applies (within MANUAL_REACH_S = pipeline.ROLL_SECONDS)
        if segment.proc0/fps-MANUAL_REACH_S <= t <= segment.proc1/fps+MANUAL_REACH_S:
            reached |= np.abs(grid-t) <= REACH_S
    out = []

    def make(a, unfused):
        H, n = (field.orient(np.asarray(a['H'], np.float64), width, height), 1) if unfused else fused(a, kept, G, width, height, neighbours)
        if H is None:
            return None
        points = points_of(H, width, height, size)
        if not _valid(points, width, height, size):
            return None
        return {'time': round(float(a['time']), 6), 'points': points, 'source': 'discovery', 'frame': a['index'],
                'observability': round(float(a['observability']), 4), 'agreements': int(a['agreements']), 'fusedAnchors': n,
                'H': np.asarray(H).tolist()}
    for unfused in (False, True):
        failed = set()
        while len(out) < PER_SEGMENT:
            best, key = None, None
            for a in cands:
                if a['index'] in failed or any(abs(a['index']-o['frame'])/fps < MIN_GAP_S for o in out):
                    continue
                gain = int(np.count_nonzero(~reached & (np.abs(grid-a['time']) <= REACH_S)))
                if gain and (key is None or (gain, score(a), -a['index']) > key):
                    best, key = a, (gain, score(a), -a['index'])
            if best is None:
                break
            k = make(best, unfused)
            if k is None:
                failed.add(best['index'])
                continue
            out.append(k)
            reached |= np.abs(grid-best['time']) <= REACH_S
    return sorted(out, key=lambda k: k['frame'])


CAMERA_FRAMES = 40         # kept anchors' frames the match camera's place is refined on (spread over the match; 30 and 60 agree)
CAMERA_MIN_PRECISION = .5  # median paint precision of those frames for the place to be handed to the segments (BAR-RMA .74)
CAMERA_AGREE_PRECISION = .4   # ... or at least this, when the place's fits agree with the anchors' own homographies ...
CAMERA_AGREE_M = 1.0       # ... to this median ground distance (place_verdict)


def place_verdict(camera, precision, seen, homographies, size):
    """Is a refined camera place handed to the segments? (ok, median precision, agreement in metres, note). The median
    paint precision of its frames reaches CAMERA_MIN_PRECISION, or reaches CAMERA_AGREE_PRECISION while each frame
    fitted at the place (camera_fit.settle from its anchor) lies within CAMERA_AGREE_M of the anchor's own homography on
    the ground (median over the frames, registration._disagreement): the anchors were solved without the place (the
    keyless midfield route) and kept by the discovery's rules, so a place they confirm is right however little of the
    paint the frames show. Measured on the 40 frames of six matches (the frames' own paint, pitch.paint_thresholds):
    the right places agree to .26-.63 m (Bosnia .98: its long zoom leaves the place free along the line of sight) at
    precisions of .63-.95; places moved 8 or 15 m back, 6 m sideways or 4 m up agree only to 1.4-7.0 m (precisions of
    .13-.47 where the precision rule does not take them), and moved 8 m closer and 3 m lower, along the line of sight,
    to .81-1.15 m (the amateur's 4.2 m) at .25-.36 (PSG v Barcelona's .84 m at .33).
    Why the second way: PSG v Barcelona's right place scored .44 on its dim evening paint with the fixed paint
    thresholds and was refused, which left 63.5% of its play unplaced and every goal's kick-off unseen; the frames' own
    paint lifts it to .63, and footage darker still may need the anchors' word."""
    from soccer import camera_fit
    median = float(np.median(precision)) if len(precision) else 0.0
    d = []
    for (ev, _, _), H in zip(seen, homographies):
        H = np.asarray(H, np.float64)
        fitted = camera_fit.settle(camera, ev, H)
        anchor = field.orient(H, camera.width, camera.height)
        d.append(math.inf if fitted is None or anchor is None else registration._disagreement(fitted, anchor, camera.width, camera.height, size))
    agreement = float(np.median(d)) if d else math.inf
    if median >= CAMERA_MIN_PRECISION or (median >= CAMERA_AGREE_PRECISION and agreement <= CAMERA_AGREE_M):
        return True, median, agreement, None
    shown = f'{agreement:.2f} m' if math.isfinite(agreement) else 'none'
    return False, median, agreement, f'the camera place does not fit the paint (median precision {median:.2f}; agreement with the anchors {shown})'


def match_camera(index, rows, source, width, height, size=None, frames=CAMERA_FRAMES, cancelled=None):
    """The place the match's camera stands, for the segments' per-tick fits (soccer/camera_fit.py), or None: refined on
    the paint of up to `frames` kept anchors' frames (spread over the match; rows: the discovery rows discover() was
    given, which hold the anchors' homographies) from the consensus camera
    (camera_fit.refine_place), and kept when place_verdict accepts it (the frames' median paint precision reaches
    CAMERA_MIN_PRECISION, or a lower one with the anchors confirming the place on the ground). Only for
    an index that was not refused; the low-observability tier too (the user's Veo match: its picture is a pinhole
    camera's after all, the place (52.4, 71.4) 5.0 m high fits 40 kept frames at a median precision of .79; simulated
    on its worst segment, 73:38-76:32, the fits were right on 214 of 216 s at .86 where the run's own were wrong on
    all of them). A camera only 3.4 m behind the near touchline is not a perfect pinhole there: the near touchline can
    sit some 100 px (under half a metre on the ground) off in views along it. Returns {'position': [x, y], 'height',
    'frames', 'precision', 'consensus': {...}} or None; the reason it is None goes in index['matchCameraNote']."""
    from soccer import camera_fit, pitch
    size = size or field.PitchSize()
    if not index or index.get('refused') or not index.get('camera'):
        return None
    kept = [int(k[0]) for k in index.get('keptAnchors') or ()]
    if len(kept) < 5:
        index['matchCameraNote'] = f'too few kept anchors to place the camera ({len(kept)})'
        return None
    cam = index['camera']
    camera = camera_fit.MatchCamera(cam['position'][0], cam['position'][1], cam['height'], width, height, size)
    picks = sorted({kept[int(round(i))] for i in np.linspace(0, len(kept)-1, min(frames, len(kept)))})
    images = {}
    capture = cv2.VideoCapture(str(source))
    if not capture.isOpened():
        index['matchCameraNote'] = f'cannot open {source}'
        return None
    fps = float(capture.get(cv2.CAP_PROP_FPS)) or 25.0
    seen = []
    try:
        position = None
        for i in picks:
            if cancelled is not None and cancelled():
                return None
            frame, _, position = _read(capture, i, position, fps)
            if frame is None:
                continue
            if frame.shape[1] != width or frame.shape[0] != height:
                frame = cv2.resize(frame, (int(width), int(height)), interpolation=cv2.INTER_AREA)
            images[i] = frame
    finally:
        capture.release()
    anchors = {int(r['index']): r for r in rows if r.get('ok') and r.get('H') is not None}
    homographies = []
    for i, frame in images.items():
        H = anchors.get(i, {}).get('H')
        if H is None:
            continue
        start = camera.params(np.asarray(H, np.float64))
        if start is None:
            continue
        ev = camera_fit.Evidence(pitch.line_masks(frame), width, height)
        if ev.count < 40:
            continue
        seen.append((ev, start[0], start[1]))
        homographies.append(H)
    if len(seen) < 5:
        index['matchCameraNote'] = f'too few readable anchor frames to place the camera ({len(seen)})'
        return None
    done = camera_fit.refine_place(camera, seen)
    if done is None:
        index['matchCameraNote'] = 'the camera place did not converge'
        return None
    refined, precision = done
    ok, median, agreement, note = place_verdict(refined, precision, seen, homographies, size)
    if not ok:
        index['matchCameraNote'] = note
        return None
    out = refined.to_json()
    return {'position': out['position'], 'height': out['height'], 'frames': len(seen), 'precision': round(median, 3),
            'agreement': round(agreement, 2) if math.isfinite(agreement) else None,
            'consensus': {'position': cam['position'], 'height': cam['height']}}


WINDOW_STEP_S = 2.0        # seconds between the frames a single run solves to find its camera (window_camera)
WINDOW_MAX_FRAMES = 200    # ... at most per span (a widened span of 780 s: one every 3.9 s)
WINDOW_WIDEN_S = (120.0, 300.0)   # ... and when the run's own window has too few centre-circle views, these much more on
                           # each side (BAR-RMA 85:00-86:00, penalty boxes all minute: no centre circle in the window;
                           # discovery's 2 s samples find 8 well-observed anchors within 2 min of it, 35 within 5)
WINDOW_PLACE_FRAMES = 20   # kept frames the place is refined on


def window_camera(source, start, finish, width, height, size=None, cancelled=None, progress=None, widen=WINDOW_WIDEN_S):
    """Where the camera stands for a single run (no full-match discovery: the page's segment mode), or None: frames
    WINDOW_STEP_S apart over [start, finish] solved by the keyless midfield route (solve_frame), the consensus of the
    well-observed pinhole anchors (MIN_OBS; at least MIN_PINHOLE of them, CONSENSUS_SHARE within the tolerances), the
    place refined on the kept frames' paint (camera_fit.refine_place) and kept when place_verdict accepts it (a share
    from PAINT_SHARE up only at CAMERA_MIN_PRECISION, as discover's _paint_confirms). While fewer than MIN_PINHOLE
    well-observed anchors are found the span widens (widen: seconds
    on each side); with enough of them that do not agree or do not fit, widening would not help and it stops. Footage
    whose anchors never reach MIN_OBS (a Veo, a pole camera) gets none, as in match_camera. Measured on 60 s windows
    (6-8 s each): BAR-RMA 16:05 and CAN-ISL 30:00 found within .45 m of the match's place, the Veo none.
    Returns {'position', 'height', 'frames', 'precision', 'anchors', 'span', 'source': 'window'} or None."""
    from soccer import camera_fit, pitch
    size = size or field.PitchSize()
    capture = cv2.VideoCapture(str(source))
    if not capture.isOpened():
        return None
    fps = float(capture.get(cv2.CAP_PROP_FPS)) or 25.0
    total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    duration = total/fps if total > 0 else float(finish)
    rows, masks, solved, position = [], {}, set(), None
    spans = [(float(start), float(finish))]+[(max(0.0, float(start)-w), min(duration, float(finish)+w)) for w in widen]
    try:
        for n_span, (a, b) in enumerate(spans):
            first, last = int(math.ceil(a*fps)), int(math.floor(b*fps))-1
            if last <= first:
                continue
            step = max(WINDOW_STEP_S, (last-first)/fps/WINDOW_MAX_FRAMES)
            indices = sorted(({int(round(first+k*step*fps)) for k in range(int((last-first)/(step*fps))+1)} & set(range(first, last+1)))-solved)
            for n, index in enumerate(indices):
                if cancelled is not None and cancelled():
                    return None
                if progress is not None:
                    progress(min(1.0, (n_span+n/max(1, len(indices)))/len(spans)))
                solved.add(index)
                frame, stamp, position = _read(capture, index, position, fps)
                if frame is None:
                    continue
                if frame.shape[1] != width or frame.shape[0] != height:
                    frame = cv2.resize(frame, (int(width), int(height)), interpolation=cv2.INTER_AREA)
                row = solve_frame(frame, stamp, size)
                row['index'] = index
                rows.append(row)
                if row.get('ok') and (row.get('observability') or 0.0) >= MIN_OBS:
                    m = pitch.line_masks(frame)
                    masks[index] = {k: m[k] for k in ('h_line', 'v_line', 'h_paint', 'v_paint')}
            pinhole = [r for r in rows if r.get('ok') and r.get('route') == 'pinhole' and r.get('camera')]
            observed = [r for r in pinhole if (r.get('observability') or 0.0) >= MIN_OBS]
            if len(observed) >= MIN_PINHOLE:
                # Few anchors make a noisy consensus (BAR-RMA 85:00 +-2 min: 10 well-observed, 5 of them agreeing): a
                # span that does not settle it widens like one with too few.
                found = _window_place(rows, observed, masks, width, height, size)
                if found is not None:
                    return found | {'anchors': len(observed), 'span': [round(a, 2), round(b, 2)], 'source': 'window'}
            elif len(pinhole) >= MIN_PINHOLE and not observed:
                return None   # the centre circle is seen and solved, never well (a Veo, a pole camera): wider spans would not change that
    finally:
        capture.release()
    return None


def _window_place(rows, observed, masks, width, height, size):
    """window_camera's decision over its solved rows: the consensus, the kept frames, the refined place, or None."""
    from soccer import camera_fit
    anchors = [r for r in rows if r.get('ok') and r.get('H') is not None]
    found = consensus(anchors)
    if found is None:
        return None
    centre, elevation, share, n = found
    if share < PAINT_SHARE:
        return None
    kept = [a for a in observed if _camera_ok(a, centre, elevation) and a['index'] in masks]
    if len(kept) < MIN_PINHOLE:
        return None
    camera = camera_fit.MatchCamera(centre[0], centre[1], elevation, width, height, size)
    picks = [kept[int(round(i))] for i in np.linspace(0, len(kept)-1, min(WINDOW_PLACE_FRAMES, len(kept)))]
    seen, homographies = [], []
    for a in picks:
        start_params = camera.params(np.asarray(a['H'], np.float64))
        ev = camera_fit.Evidence(masks[a['index']], width, height)
        if start_params is not None and ev.count >= 40:
            seen.append((ev, start_params[0], start_params[1]))
            homographies.append(a['H'])
    if len(seen) < MIN_PINHOLE:
        return None
    done = camera_fit.refine_place(camera, seen)
    if done is None:
        return None
    refined, precision = done
    ok, median, agreement, _ = place_verdict(refined, precision, seen, homographies, size)
    if not ok or (share < CONSENSUS_SHARE and median < CAMERA_MIN_PRECISION):   # a weak consensus needs the paint's word
        return None
    out = refined.to_json()
    return {'position': out['position'], 'height': out['height'], 'frames': len(seen), 'precision': round(median, 3),
            'agreement': round(agreement, 2) if math.isfinite(agreement) else None}


KNOWN_CAMERA_FILE = 'camera.json'   # in a video's runs folder: the place a single run of it found (window_camera)


def known_camera(video_dir):
    """The place of this video's camera found earlier, for a single run of it: the newest full match whose calibration
    index has one, else the one a single run found and kept (KNOWN_CAMERA_FILE). {'position', 'height', 'source'} or
    None."""
    import json
    from pathlib import Path
    root = Path(video_dir)
    matches = root/'matches'
    for folder in sorted((p for p in matches.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True) if matches.is_dir() else ():
        try:
            index = json.loads((folder/'calibration'/'discovery.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        camera = index.get('matchCamera') if isinstance(index, dict) and not index.get('refused') else None
        if isinstance(camera, dict) and 'position' in camera and 'height' in camera:
            return {'position': list(camera['position']), 'height': camera['height'], 'source': f'match {folder.name}'}
    try:
        camera = json.loads((root/KNOWN_CAMERA_FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if isinstance(camera, dict) and 'position' in camera and 'height' in camera:
        return {'position': list(camera['position']), 'height': camera['height'], 'source': camera.get('source') or 'window'}
    return None


def keep_camera(video_dir, camera):
    """Keep the place a single run found (window_camera's answer) for this video's later single runs (known_camera)."""
    import json
    from pathlib import Path
    if not isinstance(camera, dict) or camera.get('source') != 'window':
        return
    path = Path(video_dir)/KNOWN_CAMERA_FILE
    path.write_text(json.dumps({k: camera[k] for k in ('position', 'height', 'frames', 'precision', 'span', 'source') if k in camera}, indent=1),
                    encoding='utf-8')


def keyframes_for(index, segment):
    """A segment's synthetic keyframes ({time, points: [{name, x, y}]} normalized, the server's calibration format, with
    their record keys) from the match calibration index; segment is a plan.Segment or its index."""
    k = segment if isinstance(segment, int) else segment.index
    entry = next((s for s in index.get('segments') or () if s['index'] == k), None)
    if entry is None or index.get('refused'):
        return []
    frames = set(entry.get('frames') or ())
    return [dict(kf) for kf in index.get('keyframes') or () if kf['frame'] in frames]
