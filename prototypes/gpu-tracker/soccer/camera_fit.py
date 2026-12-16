"""Pitch registration from a known camera place: every frame of a stadium camera fitted to its painted markings.

Why: a stadium camera pans and zooms about one place, so once that place is known (fullmatch/calibration.py finds it
for a match) every frame's homography has only 4 unknowns left: the focal length and the camera's rotation. The
per-segment routes solve 8 (field.fit) or carry a midfield anchor through the camera motion, and on BAR-RMA (LaLiga's
high tactical camera) they were wrong more than they were right: scored on the paint once a second, 1714 of the 4415
seconds the page showed a pitch for were right, 574 clearly wrong, 1080 doubtful, and 1571 seconds of grass had no
pitch at all (the centre circle drawn on a penalty box, a penalty box in the stands). With the camera place known the
same frames fit: five whole segments (905 s, the user's screenshots among them) simulated with this module from the
segments' own camera motion were fitted on every second, all of them right by eye (the median paint precision .61-.77;
the run's own fits there .09-.44).

The camera: square pixels, the principal point at the image centre (camera_of in fullmatch/calibration.py), no lens
distortion (BAR-RMA's longest lines bow by less than half a pixel at 640 px over the full width). World coordinates are
pitch metres with z DOWN (x along the length, y from the far touchline to the near one, so that the image's left is
x = 0 for a camera on the near side): a camera above the pitch has a negative z. H (world metres -> image pixels) =
K R [e1 | e2 | -C].

The paint (Evidence): pitch.line_masks' thin bright ridges with grass on both sides (h_paint | v_paint: the ridge with
the frame's own thresholds, pitch.paint_thresholds, so that the dim markings of an evening match count), without
compact blobs (a white shirt), the people's boxes masked; its distance transform tells, for any mask pixel, how far and
where the nearest paint is.

  snap    from a prior homography (the model carried by the camera motion): the closest camera at the known place
          (params), then an ICP of the 4 parameters on the paint (point-to-line residuals, Cauchy weights, gates
          shrinking from 6 to 2 mask pixels, a weak pull towards the prior so a frame with one marking does not slide
          along it). Kept when it lands on the paint (SNAP) and moves the view by at most SNAP_SHIFT_PX.
  search  no prior: the frame's straight paint lines (Hough, refitted) taken two at a time against every ordered pair of
          the pitch's straight markings; with the camera place known two line correspondences fix the focal length
          (the angle between their interpretation planes) and the rotation (the planes' normals), so each pair gives at
          most four cameras, kept when the camera stays level (roll) and looks down. The candidates are scored on the
          paint, the best refined by the ICP, and the one explaining the most paint with the fewest stray markings wins
          (precision x recall: a fit that shows one touchline and pushes everything else out of the frame explains
          little). Kept only on the stricter SEARCH rule with at least two distinct markings that are not parallel.
          When the pairs give nothing (one straight line found: a far touchline too faint, the rest a circle), single
          lines are tried with a level horizon over a grid of focal lengths (level_hypotheses).
  challenge  a search run now and then while snaps hold: it replaces the chain when it explains the paint clearly
          better and shows another view (challenger_wins), since a snap cannot leave a wrong view its paint half confirms.

The precision (the share of the in-view marking length lying on paint) of right fits is .5-.8, not 1: players stand on
the lines, far lines are faint and the mask is 640 px wide; wrong fits score under .4. The recall is the share of the
frame's paint the projected markings explain (people's white kits and advertising boards keep it under 1).

Observability (what an anchor of the fit is worth, 0..1): the 4 parameters' covariance from the final ICP, carried to
metres over the visible ground (the 90th percentile of the position uncertainty, sigmaMetres): exp(-sigma/SIGMA_SCALE).
A frame with the centre circle and a box is pinned to a few decimetres; one with a single line is not.
"""
import math
from dataclasses import dataclass, field as dc_field

import cv2
import numpy as np

from . import field

DOWN = np.array([0.0, 0.0, 1.0])
SAMPLE_STEP = .5          # metres between the world samples of the markings
COARSE_STEP = 1.0         # ... for scoring the search's candidates
MIN_BLOB_LONG = 6.0       # paint components kept: long ones (major spread in mask pixels) ...
MAX_BLOB_THIN = 1.3       # ... or thin ones (minor spread); a white shirt is neither
MIN_BLOB = 3              # mask pixels a paint component needs
HIT_PX, MISS_PX = 1.0, 2.5   # mask pixels: a marking sample this close to paint hits, this far misses
SNAP = {'precision': .45, 'recall': .25, 'hit': 120.0}       # a snap is kept when it lands on the paint this well
SEARCH = {'precision': .55, 'recall': .40, 'hit': 200.0}     # ... and a search, which has no prior to agree with
SNAP_SHIFT_PX = 60.0      # image pixels (1080p, scaled with the frame height): the most a snap may move the visible ground from its prior
SNAP_GATES = (6.0, 4.0, 3.0, 2.0)          # mask pixels: ICP correspondence gates of a snap
SEARCH_GATES = (12.0, 8.0, 5.0, 3.0, 2.0)  # ... of a search candidate (it starts further off)
SNAP_PRIOR = 2.0          # weight of the pull towards the prior's parameters (squared mask pixels per unit)
SEARCH_LINES = 6          # detected lines a search pairs
SEARCH_KEEP = 40          # candidates refined per search
PRESCORE_KEEP = 1500      # candidates scored on all the coarse samples (more are first ranked on a quarter of them)
LEVEL_FOCALS = 64         # focal lengths (a log grid over the focal range) a one-line search tries ...
LEVEL_LINES = 4           # ... on this many of the longest detected lines ...
LEVEL_ROLLS = (-.8, 0.0, .8)   # ... at these rolls (degrees): a detected line leans by up to half a degree
LEVEL_FLAT = .15          # a marking plane this close to containing the view direction leaves the tilt free ...
LEVEL_TILTS = np.radians(np.arange(1.0, 46.0, 1.0))   # ... and these tilts are tried instead
LEVEL_TOL = .0015         # the plane-normal mismatch a tilt of that grid may leave
CHALLENGE_MARGIN = .08    # a search replaces the view a snap chain holds when its precision x recall is this much higher ...
CHALLENGE_SHIFT_PX = 30.0 # ... and it shows another view (image pixels at 1080p, scaled with the frame height)
MAX_ROLL = math.radians(8.0)   # a stadium camera's horizon stays level
FOCAL_RANGE = (500.0, 12000.0) # pixels (1080p, scaled with the frame height)
MARKING_HIT = 25.0        # mask pixels of a marking's length on paint for it to count as seen
SIGMA_SCALE = 1.5         # metres: observability = exp(-sigma / SIGMA_SCALE)
SIGMA_PX = .7             # mask pixels: the paint's positional noise assumed for the covariance


def rodrigues(w):
    w = np.asarray(w, np.float64)
    th = float(np.linalg.norm(w))
    if th < 1e-12:
        return np.eye(3)
    k = w/th
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3)+math.sin(th)*K+(1-math.cos(th))*(K @ K)


def _frame(u, v):
    e1 = u/np.linalg.norm(u)
    e2 = v-(v @ e1)*e1
    e2 = e2/np.linalg.norm(e2)
    return np.stack([e1, e2, np.cross(e1, e2)], axis=1)


@dataclass
class Fit:
    H: np.ndarray            # world metres -> image pixels, oriented
    focal: float
    R: np.ndarray
    quality: dict            # hit, miss, inview, precision, recall (quality())
    observability: float
    sigma: float             # metres: the 90th percentile of the position uncertainty over the visible ground
    how: str                 # 'snap' | 'search'
    markings: list = dc_field(default_factory=list)   # the markings seen on the paint

    def details(self):
        q = self.quality
        return {'route': f'camera-{self.how}', 'focalPx': round(self.focal, 1), 'precision': round(q['precision'], 3), 'recall': round(q['recall'], 3),
                'sigmaMetres': round(self.sigma, 2), 'score': round(self.observability, 3), 'markings': list(self.markings)}


class MatchCamera:
    """The place a match's camera stands (pitch metres; height above the pitch) and the markings seen from it."""

    def __init__(self, x, y, height, width, height_px, size=None):
        self.C = np.array([float(x), float(y), -abs(float(height))])
        self.width, self.height = int(width), int(height_px)
        self.focal_range = (FOCAL_RANGE[0]*self.height/1080, FOCAL_RANGE[1]*self.height/1080)
        self.shift_limit = SNAP_SHIFT_PX*self.height/1080
        self.challenge_shift = CHALLENGE_SHIFT_PX*self.height/1080
        self.size = size or field.PitchSize()
        self.world, self.tangent, self.mark = _samples(self.size, SAMPLE_STEP)
        self.coarse, _, _ = _samples(self.size, COARSE_STEP)
        self.names = [name for name, _, _ in field.lines(self.size)]+[a[0] for a in field.arcs(self.size) if not a[0].startswith('corner')]
        self.planes = []
        for name, a, b in field.lines(self.size):
            n = np.cross(np.array([a[0], a[1], 0.0])-self.C, np.array([b[0], b[1], 0.0])-self.C)
            self.planes.append((name, n/np.linalg.norm(n), np.array(b, float)-np.array(a, float)))

    @classmethod
    def from_config(cls, data, width, height, size=None):
        """The match camera of a segment config ({'position': [x, y], 'height': h}), or None."""
        try:
            x, y = (float(v) for v in data['position'])
            h = float(data['height'])
        except (KeyError, TypeError, ValueError):
            return None
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(h)) or h <= 1.0:
            return None
        return cls(x, y, h, width, height, size)

    def to_json(self):
        return {'position': [round(float(self.C[0]), 3), round(float(self.C[1]), 3)], 'height': round(float(-self.C[2]), 3)}

    def homography(self, f, R):
        K = np.array([[f, 0, self.width/2], [0, f, self.height/2], [0, 0, 1.0]])
        return K @ R @ np.array([[1.0, 0, -self.C[0]], [0, 1.0, -self.C[1]], [0, 0, -self.C[2]]])

    def params(self, H):
        """(focal, rotation, rms px) of the camera at this place closest to H on the ground H shows (a grid of image
        points), or None."""
        H = field.orient(np.asarray(H, np.float64), self.width, self.height)
        if H is None:
            return None
        xs, ys = np.linspace(.05, .95, 8)*self.width, np.linspace(.15, .95, 6)*self.height
        img = np.array([(x, y) for y in ys for x in xs])
        try:
            img = img[field.image_depth(H, img) > 1e-9]
            if len(img) < 6:
                return None
            world = field.unproject(H, img)
        except np.linalg.LinAlgError:
            return None
        if not np.isfinite(world).all():
            return None
        centre = world[np.argmin(np.hypot(img[:, 0]-self.width/2, img[:, 1]-self.height/2))]
        R0 = look_at(self.C, centre)
        p = np.array([math.log(2000.0), 0.0, 0.0, 0.0])

        def proj(p):
            return field.project(self.homography(math.exp(p[0]), rodrigues(p[1:]) @ R0), world)
        for _ in range(30):
            r0 = (proj(p)-img).ravel()
            if not np.isfinite(r0).all():
                return None
            J = np.empty((len(r0), 4))
            for j in range(4):
                d = np.zeros(4)
                d[j] = 1e-6
                J[:, j] = ((proj(p+d)-img).ravel()-r0)/1e-6
            step = np.linalg.lstsq(J, -r0, rcond=None)[0]
            if not np.isfinite(step).all():
                return None
            p = p+np.clip(step, -.5, .5)
            if np.abs(step).max() < 1e-9:
                break
        f = math.exp(p[0])
        if not self.focal_range[0] <= f <= self.focal_range[1]:
            return None
        r = proj(p)-img
        return f, rodrigues(p[1:]) @ R0, float(np.sqrt(np.mean(np.sum(r*r, axis=1))))


def look_at(C, g, roll=0.0):
    """World -> camera rotation (rows: right, down, forward) of a camera at C looking at the ground point g."""
    fwd = np.array([g[0], g[1], 0.0])-C
    fwd = fwd/np.linalg.norm(fwd)
    right = np.cross(DOWN, fwd)
    right = right/np.linalg.norm(right)
    R = np.stack([right, np.cross(fwd, right), fwd])
    if roll:
        c, s = math.cos(roll), math.sin(roll)
        R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]) @ R
    return R


def _samples(size, step):
    """World samples of the painted markings (lines, the centre circle, the penalty arcs; not the corner arcs): points
    (N, 2), unit tangents (N, 2), marking index (N,)."""
    pts, tan, ids = [], [], []
    k = 0
    for name, a, b in field.lines(size):
        a, b = np.asarray(a, float), np.asarray(b, float)
        L = float(np.hypot(*(b-a)))
        n = max(2, int(round(L/step))+1)
        t = np.linspace(0, 1, n)
        pts.append(a+(b-a)*t[:, None])
        tan.append(np.repeat(((b-a)/L)[None], n, axis=0))
        ids.append(np.full(n, k))
        k += 1
    for name, c, r, s, e in field.arcs(size):
        if name.startswith('corner'):
            continue
        n = max(8, int(abs(math.radians(e-s))*r/step)+1)
        th = np.radians(np.linspace(s, e, n))
        pts.append(np.c_[c[0]+r*np.cos(th), c[1]-r*np.sin(th)])
        tan.append(np.c_[-np.sin(th), -np.cos(th)])
        ids.append(np.full(n, k))
        k += 1
    return np.concatenate(pts), np.concatenate(tan), np.concatenate(ids)


class Evidence:
    """A frame's paint on the grass (pitch.line_masks resolution): the clean paint mask, the distance (mask pixels) of
    every mask pixel to the nearest paint pixel and where that pixel is. boxes: the people's normalized [x, y, w, h]
    boxes, masked out (a white kit on the grass is a thin bright ridge too)."""

    def __init__(self, masks, width, height, boxes=()):
        # The frame's own paint thresholds when the masks carry them (pitch.paint_thresholds: dark, smooth grass
        # relaxes the fixed ridge), else the fixed ridge.
        h_line, v_line = masks.get('h_paint', masks['h_line']), masks.get('v_paint', masks['v_line'])
        self.mh, self.mw = h_line.shape
        self.sx, self.sy = self.mw/width, self.mh/height
        # pitch.line_masks shrinks the frame with INTER_AREA: mask pixel j covers image pixels [j/sx, (j+1)/sx), its
        # centre at image x = (j+.5)/sx-.5 (pixel centres at integers), i.e. at mask x = j+ox. Without the offset every
        # fit sat a third of a mask pixel (1 px at 1080p) off, .3-.7 m at the far end of a box.
        self.ox, self.oy = .5-.5*self.sx, .5-.5*self.sy
        paint = (h_line | v_line).astype(np.uint8)
        for x, y, w, h in boxes or ():
            x0, y0 = int(math.floor(x*self.mw))-1, int(math.floor(y*self.mh))-1
            x1, y1 = int(math.ceil((x+w)*self.mw))+1, int(math.ceil((y+h)*self.mh))+1
            paint[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = 0
        self.paint = _clean(paint)
        self.count = int(self.paint.sum())
        if self.count:
            D, labels = cv2.distanceTransformWithLabels((~self.paint).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
            ys, xs = np.nonzero(self.paint)   # raster order: label i is the i-th paint pixel
            table = np.zeros((len(xs)+1, 2), np.float32)
            table[1:, 0], table[1:, 1] = xs, ys
            self.D, self.nearest = D, table[labels]
        else:
            self.D = np.full((self.mh, self.mw), 1e3, np.float32)
            self.nearest = np.zeros((self.mh, self.mw, 2), np.float32)


def _clean(paint):
    """The paint without compact blobs: a connected component is kept when it is thin (its minor spread at most
    MAX_BLOB_THIN mask pixels) or long (its major spread at least MIN_BLOB_LONG), and has MIN_BLOB pixels."""
    n, lab = cv2.connectedComponents(paint, connectivity=8)
    if n <= 1:
        return paint.astype(bool)
    ys, xs = np.nonzero(paint)
    L = lab[ys, xs]
    cnt = np.bincount(L, minlength=n).astype(float)
    c = np.maximum(cnt, 1)
    mx, my = np.bincount(L, xs, n)/c, np.bincount(L, ys, n)/c
    cxx = np.bincount(L, xs*xs*1.0, n)/c-mx*mx
    cyy = np.bincount(L, ys*ys*1.0, n)/c-my*my
    cxy = np.bincount(L, xs*ys*1.0, n)/c-mx*my
    tr, det = cxx+cyy, cxx*cyy-cxy*cxy
    disc = np.sqrt(np.maximum(tr*tr/4-det, 0))
    l1, l2 = tr/2+disc, np.maximum(tr/2-disc, 0)
    keep = ((np.sqrt(l2) <= MAX_BLOB_THIN) | (np.sqrt(l1) >= MIN_BLOB_LONG)) & (cnt >= MIN_BLOB)
    keep[0] = False
    return keep[lab]


# ---------- projection and scoring ----------
def _project(camera, f, R, pts, ev):
    """World points -> mask pixel coordinates (pixel j at j), and whether each is in front of the camera."""
    X = (np.c_[pts, np.zeros(len(pts))]-camera.C) @ R.T
    z = X[:, 2]
    ok = z > 1e-6
    zs = np.where(ok, z, 1.0)
    u = (f*X[:, 0]/zs+camera.width/2)*ev.sx-ev.ox
    v = (f*X[:, 1]/zs+camera.height/2)*ev.sy-ev.oy
    ok &= np.isfinite(u) & np.isfinite(v)
    return np.where(ok, u, -1e4), np.where(ok, v, -1e4), ok


def _score_many(camera, fs, Rs, ev, world, hit, miss):
    """For B cameras: (hit length, miss length, in-view length) in mask pixels; a sample counts by the image length it
    stands for (its spacing to the next sample, at most 3 px)."""
    X = np.einsum('bij,nj->bni', Rs, np.c_[world, np.zeros(len(world))]-camera.C)
    z = X[..., 2]
    front = z > 1e-6
    zs = np.where(front, z, 1.0)
    u = (fs[:, None]*X[..., 0]/zs+camera.width/2)*ev.sx-ev.ox
    v = (fs[:, None]*X[..., 1]/zs+camera.height/2)*ev.sy-ev.oy
    good = front & np.isfinite(u) & np.isfinite(v)
    u, v = np.where(good, u, -1e4), np.where(good, v, -1e4)
    wlen = np.clip(np.hypot(np.diff(u, axis=1, append=u[:, -1:]), np.diff(v, axis=1, append=v[:, -1:])), 0, 3.0)
    inside = good & (u >= 0) & (u < ev.mw-1) & (v >= 0) & (v < ev.mh-1)
    d = ev.D[np.clip(np.rint(v).astype(np.int64), 0, ev.mh-1), np.clip(np.rint(u).astype(np.int64), 0, ev.mw-1)]
    return (wlen*(inside & (d <= hit))).sum(axis=1), (wlen*(inside & (d > miss))).sum(axis=1), (wlen*inside).sum(axis=1)


def quality(camera, f, R, ev):
    """hit / miss / in-view marking length (mask pixels), precision (hit share of the in-view length), recall (share
    of the frame's paint within 3 mask pixels of a projected marking) and the markings seen (MARKING_HIT on paint)."""
    u, v, ok = _project(camera, f, R, camera.world, ev)
    wlen = np.clip(np.hypot(np.diff(u, append=u[-1:]), np.diff(v, append=v[-1:])), 0, 3.0)
    inside = ok & (u >= 0) & (u < ev.mw-1) & (v >= 0) & (v < ev.mh-1)
    ui, vi = np.clip(np.rint(u).astype(np.int64), 0, ev.mw-1), np.clip(np.rint(v).astype(np.int64), 0, ev.mh-1)
    d = ev.D[vi, ui]
    hits = inside & (d <= HIT_PX)
    h, m, n = float((wlen*hits).sum()), float((wlen*(inside & (d > MISS_PX))).sum()), float((wlen*inside).sum())
    per = np.bincount(camera.mark[hits], weights=wlen[hits], minlength=len(camera.names))
    seen = [camera.names[i] for i in np.flatnonzero(per >= MARKING_HIT)]
    canvas = np.zeros((ev.mh, ev.mw), np.uint8)
    canvas[vi[inside], ui[inside]] = 1
    canvas = cv2.dilate(canvas, np.ones((7, 7), np.uint8))
    recall = float((canvas.astype(bool) & ev.paint).sum()/ev.count) if ev.count else 0.0
    return {'hit': h, 'miss': m, 'inview': n, 'precision': h/n if n else 0.0, 'recall': recall, 'markings': seen}


def _two_directions(camera, seen):
    """Do the seen markings constrain both directions: two straight ones that are not parallel, or an arc and a line?"""
    dirs = []
    arcs = False
    for name in seen:
        plane = next((p for p in camera.planes if p[0] == name), None)
        if plane is None:
            arcs = True
            continue
        d = plane[2]/np.linalg.norm(plane[2])
        dirs.append(d)
    if arcs and dirs:
        return True
    return any(abs(float(a @ b)) < .5 for i, a in enumerate(dirs) for b in dirs[i+1:])


# ---------- the 4-parameter ICP ----------
def _icp(camera, ev, f0, R0, gates, prior_weight=0.0, iterations=25):
    """ICP of (log focal, rotation) from (f0, R0) on the paint. Returns (focal, R, normal matrix of the last step, robust
    residual scale) or None."""
    p = np.array([math.log(f0), 0.0, 0.0, 0.0])
    world, tangent = camera.world, camera.tangent
    gi = 0
    A = None
    scale = SIGMA_PX
    for _ in range(iterations):
        gate = gates[min(gi, len(gates)-1)]
        R = rodrigues(p[1:]) @ R0
        f = math.exp(p[0])
        u, v, ok = _project(camera, f, R, world, ev)
        inside = ok & (u >= 1) & (u < ev.mw-2) & (v >= 1) & (v < ev.mh-2)
        ui, vi = np.clip(np.rint(u).astype(np.int64), 0, ev.mw-1), np.clip(np.rint(v).astype(np.int64), 0, ev.mh-1)
        use = inside & (ev.D[vi, ui] <= gate)
        if use.sum() < 12:
            return None
        q = ev.nearest[vi[use], ui[use]]
        u2, v2, _ = _project(camera, f, R, world[use]+tangent[use]*.05, ev)
        tx, ty = u2-u[use], v2-v[use]
        nrm = np.hypot(tx, ty)+1e-12
        nx, ny = -ty/nrm, tx/nrm
        r0 = nx*(u[use]-q[:, 0])+ny*(v[use]-q[:, 1])
        c = max(1.0, gate/2)
        w = 1/(1+(r0/c)**2)
        J = np.empty((len(r0), 4))
        for j in range(4):
            dp = np.zeros(4)
            dp[j] = 1e-6
            Rj = rodrigues(p[1:]+dp[1:]) @ R0
            uj, vj, _ = _project(camera, math.exp(p[0]+dp[0]), Rj, world[use], ev)
            J[:, j] = (nx*(uj-u[use])+ny*(vj-v[use]))/1e-6
        A = J.T @ (J*w[:, None])
        b = -J.T @ (w*r0)
        A_reg = A+np.eye(4)*(1e-6*np.trace(A)+prior_weight)
        if prior_weight:
            b = b-prior_weight*p
        try:
            step = np.linalg.solve(A_reg, b)
        except np.linalg.LinAlgError:
            return None
        if not np.isfinite(step).all():
            return None
        p = p+np.clip(step, [-.2, -.05, -.05, -.05], [.2, .05, .05, .05])
        if not camera.focal_range[0] <= math.exp(p[0]) <= camera.focal_range[1]:
            return None
        scale = float(np.sqrt(np.sum(w*r0*r0)/max(1.0, np.sum(w))))
        if np.abs(step).max() < 1e-5:
            if gi >= len(gates)-1:
                break
            gi += 1
    return math.exp(p[0]), rodrigues(p[1:]) @ R0, A, max(scale, SIGMA_PX)


def _sigma(camera, f, R, A, scale):
    """The 90th percentile over the visible ground of the position uncertainty (metres) the 4 parameters' covariance
    leaves; inf when it cannot be computed."""
    if A is None:
        return math.inf
    try:
        cov = np.linalg.inv(A+np.eye(4)*1e-9)*scale*scale
    except np.linalg.LinAlgError:
        return math.inf
    xs, ys = np.linspace(.1, .9, 5)*camera.width, np.linspace(.2, .95, 4)*camera.height
    img = np.array([(x, y) for y in ys for x in xs])
    H0 = camera.homography(f, R)
    try:
        img = img[field.image_depth(H0, img) > 1e-9]
        if len(img) < 4:
            return math.inf
        g0 = field.unproject(H0, img)
        G = np.empty((len(img), 2, 4))
        for j in range(4):
            d = np.zeros(4)
            d[j] = 1e-6
            Hj = camera.homography(f*math.exp(d[0]), rodrigues(d[1:]) @ R)
            G[:, :, j] = (field.unproject(Hj, img)-g0)/1e-6
    except np.linalg.LinAlgError:
        return math.inf
    on = (g0[:, 0] > -5) & (g0[:, 0] < camera.size.length+5) & (g0[:, 1] > -5) & (g0[:, 1] < camera.size.width+5)
    if on.sum() >= 4:
        G = G[on]
    var = np.einsum('nij,jk,nik->ni', G, cov, G).sum(axis=1)
    s = np.sqrt(np.maximum(var, 0))
    s = s[np.isfinite(s)]
    return float(np.percentile(s, 90)) if len(s) else math.inf


def _fit(camera, ev, f, R, A, scale, how):
    H = field.orient(camera.homography(f, R), camera.width, camera.height)
    if H is None or field.sanity(H, camera.size, camera.width, camera.height):
        return None
    q = quality(camera, f, R, ev)
    sigma = _sigma(camera, f, R, A, scale)
    obs = math.exp(-sigma/SIGMA_SCALE) if math.isfinite(sigma) else 0.0
    return Fit(H=H, focal=f, R=R, quality=q, observability=float(obs), sigma=float(sigma), how=how, markings=q['markings'])


def _passes(q, rule):
    return q['precision'] >= rule['precision'] and q['recall'] >= rule['recall'] and q['hit'] >= rule['hit']


def shift_px(Ha, Hb, width, height):
    """Mean displacement (pixels) of ground points spread over the image between two homographies."""
    xs, ys = np.linspace(.1, .9, 4)*width, np.linspace(.15, .95, 4)*height
    px = np.array([(x, y) for y in ys for x in xs])
    try:
        px = px[field.image_depth(Ha, px) > 1e-9]
        if len(px) < 4:
            return math.inf
        moved = field.project(Hb, field.unproject(Ha, px))
    except np.linalg.LinAlgError:
        return math.inf
    d = np.hypot(*(moved-px).T)
    return float(d.mean()) if np.isfinite(d).all() else math.inf


def settle(camera, ev, H):
    """The camera at the known place closest to H, fitted to the paint with the search's gates and no pull towards H:
    the oriented homography, or None. No acceptance rule: for judging a place against independent solutions of the
    same frames (fullmatch/calibration.match_camera), not for a tick."""
    start = camera.params(H)
    if start is None or ev.count < 20:
        return None
    done = _icp(camera, ev, start[0], start[1], SEARCH_GATES)
    if done is None:
        return None
    return field.orient(camera.homography(done[0], done[1]), camera.width, camera.height)


def snap(camera, ev, H_prior):
    """The camera at the known place closest to H_prior, fitted to the paint; a Fit when it lands on the paint (SNAP),
    moves the view by at most SNAP_SHIFT_PX and stays a plausible view, else None."""
    if ev.count < 20:
        return None
    start = camera.params(H_prior)
    if start is None:
        return None
    f0, R0, _ = start
    done = _icp(camera, ev, f0, R0, SNAP_GATES, prior_weight=SNAP_PRIOR)
    if done is None:
        return None
    f, R, A, scale = done
    fit = _fit(camera, ev, f, R, A, scale, 'snap')
    if fit is None or not _passes(fit.quality, SNAP) or shift_px(H_prior, fit.H, camera.width, camera.height) > camera.shift_limit:
        return None
    return fit


# ---------- the search ----------
def detect_lines(paint, max_lines=SEARCH_LINES):
    """Straight lines in a paint mask (mask pixels): [((a, b, c) with a^2 + b^2 = 1, length)], longest first."""
    segs = cv2.HoughLinesP(paint.astype(np.uint8)*255, 1, np.pi/360, 14, minLineLength=18, maxLineGap=6)
    if segs is None:
        return []
    segs = segs[:, 0].astype(float)
    used = np.zeros(len(segs), bool)
    ys, xs = np.nonzero(paint)
    P = np.c_[xs, ys].astype(float)
    lines = []
    for i in np.argsort(-np.hypot(segs[:, 2]-segs[:, 0], segs[:, 3]-segs[:, 1])):
        if used[i]:
            continue
        used[i] = True
        x0, y0, x1, y1 = segs[i]
        d = np.array([x1-x0, y1-y0])
        if np.linalg.norm(d) < 1e-9:
            continue
        d = d/np.linalg.norm(d)
        n = np.array([-d[1], d[0]])
        c = -n @ [x0, y0]
        for _ in range(2):   # the paint within 1.5 px of the line, refitted by total least squares
            sel = np.abs(P @ n+c) <= 1.5
            if sel.sum() < 10:
                break
            Q = P[sel]
            m = Q.mean(axis=0)
            d = np.linalg.svd(Q-m, full_matrices=False)[2][0]
            n = np.array([-d[1], d[0]])
            c = -n @ m
        sel = np.abs(P @ n+c) <= 1.5
        if sel.sum() < 10:
            continue
        order = np.sort(P[sel] @ d)
        gaps = np.flatnonzero(np.diff(order) > 12)
        starts, ends = np.r_[0, gaps+1], np.r_[gaps, len(order)-1]
        b = int(np.argmax(order[ends]-order[starts]))
        length = float(order[ends[b]]-order[starts[b]])
        if length < 15:
            continue
        for j in range(len(segs)):   # the segments on this line are used up
            if not used[j] and abs(n @ segs[j, :2]+c) <= 2 and abs(n @ segs[j, 2:]+c) <= 2:
                used[j] = True
        if any(abs(a2*n[0]+b2*n[1]) > .999 and abs(c2-c*np.sign(a2*n[0]+b2*n[1])) < 3 for (a2, b2, c2), _ in lines):
            continue
        lines.append(((float(n[0]), float(n[1]), float(c)), length))
        if len(lines) >= max_lines:
            break
    return lines


def hypotheses(camera, lines, sx, sy, ox=0.0, oy=0.0):
    """Cameras (focal, R) at the known place that map two detected lines onto two straight markings, for every pair of
    each: the focal length from the angle between the two interpretation planes, the rotation from their normals.
    Kept: level (roll under MAX_ROLL) and looking down, focal within FOCAL_RANGE."""
    cx, cy = camera.width/2, camera.height/2
    image = []
    for (a, b, c), _ in lines:
        A, B, Cc = a*sx, b*sy, c-a*ox-b*oy   # mask pixels x_m = x*sx-ox: A*x + B*y + Cc = 0 in image pixels
        nrm = math.hypot(A, B)
        image.append((A/nrm, B/nrm, Cc/nrm))
    fmin2, fmax2 = camera.focal_range[0]**2, camera.focal_range[1]**2
    out = []
    for i in range(len(image)):
        for j in range(i+1, len(image)):
            a1, b1, c1 = image[i]
            a2, b2, c2 = image[j]
            c1p, c2p = a1*cx+b1*cy+c1, a2*cx+b2*cy+c2
            p, q = a1*a2+b1*b2, c1p*c2p
            r1, s1, r2, s2 = a1*a1+b1*b1, c1p*c1p, a2*a2+b2*b2, c2p*c2p
            for ia, (_, nA, _) in enumerate(camera.planes):
                for ib, (_, nB, _) in enumerate(camera.planes):
                    if ia == ib:
                        continue
                    dot = float(nA @ nB)
                    k2 = dot*dot
                    qa, qb, qc = p*p-k2*r1*r2, 2*p*q-k2*(r1*s2+r2*s1), q*q-k2*s1*s2
                    if abs(qa) < 1e-18:
                        roots = [-qc/qb] if abs(qb) > 1e-18 else []
                    else:
                        disc = qb*qb-4*qa*qc
                        if disc < 0:
                            continue
                        sq = math.sqrt(disc)
                        roots = [(-qb+sq)/(2*qa), (-qb-sq)/(2*qa)]
                    for F in roots:
                        if not fmin2 < F < fmax2:
                            continue
                        f = math.sqrt(F)
                        m1 = np.array([f*a1, f*b1, c1p])
                        m2 = np.array([f*a2, f*b2, c2p])
                        m1, m2 = m1/np.linalg.norm(m1), m2/np.linalg.norm(m2)
                        if abs(dot) > 1e-6 and np.sign(m1 @ m2) != np.sign(dot):
                            m2 = -m2
                        for s in (1.0, -1.0):
                            R = _frame(s*m1, s*m2) @ _frame(nA, nB).T
                            if np.linalg.det(R) < 0 or abs(R[0] @ DOWN) > math.sin(MAX_ROLL) or R[2] @ DOWN <= .02:
                                continue
                            out.append((f, R))
    return out


def level_hypotheses(camera, lines, sx, sy, ox=0.0, oy=0.0, steps=LEVEL_FOCALS, use=LEVEL_LINES, rolls=LEVEL_ROLLS):
    """Cameras from ONE detected line: for each of the longest `use` lines, every straight marking, every focal on a
    log grid over the focal range and the few rolls, the nearly level cameras at the known place that put the marking's
    interpretation plane on the line's, looking down. Returns (focals (N,), rotations (N, 3, 3)).

    For the frames where two straight lines cannot be found: BAR-RMA's last minutes show the halfway line, the centre
    circle and a far touchline too faint to detect, and the pair search found nothing for 14 s. A stadium camera's horizon
    is level (the fitted roll on BAR-RMA and the Veo match: median .2-.5 degrees, never 1), so a line, a focal and a roll
    leave the camera's pan and tilt (at most four solutions); the circle or any other paint then tells the candidates
    apart. The rolls: a halfway line seen head-on is detected leaning by half a degree (its two painted edges), which no
    level camera explains."""
    cx, cy = camera.width/2, camera.height/2
    fs = np.exp(np.linspace(math.log(camera.focal_range[0]), math.log(camera.focal_range[1]), steps))
    N = np.array([p[1] for p in camera.planes])
    rho = np.hypot(N[:, 0], N[:, 1])
    alpha = np.arctan2(N[:, 1], N[:, 0])
    out_f, out_R = [], []
    for (a, b, c), _ in lines[:use]:
        A, B, Cc = a*sx, b*sy, c-a*ox-b*oy   # as in hypotheses: the line in image pixels
        nrm = math.hypot(A, B)
        A, B, Cc = A/nrm, B/nrm, Cc/nrm
        cp = A*cx+B*cy+Cc
        M0 = np.stack([fs*A, fs*B, np.full_like(fs, cp)], axis=1)
        M0 = M0/np.linalg.norm(M0, axis=1, keepdims=True)   # the interpretation plane's normal (camera frame) per focal
        for roll in rolls:
            # R = Rz(roll) L with L level: L n = s Rz(-roll) m.
            g = math.radians(roll)
            Rz = np.array([[math.cos(g), -math.sin(g), 0.0], [math.sin(g), math.cos(g), 0.0], [0.0, 0.0, 1.0]])
            M = M0 @ Rz   # rows: Rz(-roll) m
            for f_, R_ in _level_solutions(N, rho, alpha, fs, M):
                out_f.append(f_)
                out_R.append(np.einsum('ij,njk->nik', Rz, R_))
    if not out_f:
        return np.zeros(0), np.zeros((0, 3, 3))
    return np.concatenate(out_f), np.concatenate(out_R)


def _level_solutions(N, rho, alpha, fs, M):
    """(focals, rotations) of the level cameras (rows right, down, forward) with R n = +-m for every focal (row of M,
    the plane normal in the camera frame) and marking plane (row of N), looking down."""
    # R of a level camera panned by psi and tilted down by phi: right = (-sin psi, cos psi, 0),
    # down = (-sin phi cos psi, -sin phi sin psi, cos phi), forward = (cos phi cos psi, cos phi sin psi, sin phi);
    # R n = s m (s = +-1) fixes psi from the first row and phi from the third, the second row keeps the consistent ones.
    # When the plane (nearly) contains the view direction for every tilt (the halfway line seen from a camera in line
    # with it: the Veo stands .1 m off it), the third row leaves the tilt free: a grid of tilts (LEVEL_TILTS) instead.
    def rotations(cps, sps, sph, cph):
        R = np.empty(np.broadcast(cps, sph).shape+(3, 3))
        R[..., 0, 0], R[..., 0, 1], R[..., 0, 2] = -sps, cps, 0.0
        R[..., 1, 0], R[..., 1, 1], R[..., 1, 2] = -sph*cps, -sph*sps, cph
        R[..., 2, 0], R[..., 2, 1], R[..., 2, 2] = cph*cps, cph*sps, sph
        return R
    for s in (1.0, -1.0):
        s0 = s*M[:, 0][:, None]/np.maximum(rho[None, :], 1e-12)
        ok0 = (np.abs(s0) <= 1) & (rho[None, :] > 1e-9)
        base = np.arcsin(np.clip(s0, -1, 1))
        for d in (base, math.pi-base):
            psi = alpha[None, :]-d
            cps, sps = np.cos(psi), np.sin(psi)
            u = N[None, :, 0]*cps+N[None, :, 1]*sps
            kappa = np.hypot(u, N[None, :, 2])
            c2 = s*M[:, 2][:, None]/np.maximum(kappa, 1e-12)
            ok1 = ok0 & (np.abs(c2) <= 1) & (kappa > 1e-12)
            beta = np.arctan2(N[None, :, 2], u)
            ac = np.arccos(np.clip(c2, -1, 1))
            for e in (ac, -ac):
                phi = beta+e
                sph, cph = np.sin(phi), np.cos(phi)
                ok = ok1 & (sph > .02) & (cph > 0)
                R = rotations(cps, sps, sph, cph)
                ok &= np.abs(np.einsum('fpij,pj->fpi', R, N)-s*M[:, None, :]).max(axis=2) <= 1e-6
                fi, pi = np.nonzero(ok)
                if len(fi):
                    yield fs[fi], R[fi, pi]
            flat = ok0 & (kappa < LEVEL_FLAT)
            if flat.any():
                for phi in LEVEL_TILTS:
                    sph, cph = math.sin(phi), math.cos(phi)
                    ok = flat & (np.abs(cph*u+sph*N[None, :, 2]-s*M[:, 2][:, None]) <= LEVEL_TOL)
                    ok &= (-sph*u+cph*N[None, :, 2])*(s*M[:, 1][:, None]) >= -1e-4   # the second row's sign
                    fi, pi = np.nonzero(ok)
                    if len(fi):
                        yield fs[fi], rotations(cps[fi, pi], sps[fi, pi], sph, cph)


def _prescore(camera, ev, fs, Rs, world):
    scores = []
    for s0 in range(0, len(fs), 4000):
        h, m, _ = _score_many(camera, fs[s0:s0+4000], Rs[s0:s0+4000], ev, world, 4.0, 8.0)
        scores.append(h-m)
    return np.concatenate(scores)


def _best(camera, ev, fs, Rs, staged=False):
    """Candidate cameras scored on the paint, the best SEARCH_KEEP refined by the ICP: the fit explaining the most paint
    with the fewest stray markings (precision x recall), or None. staged (the one-line search's thousands): first scored
    on every fourth coarse sample, the best PRESCORE_KEEP of them again on all."""
    if staged and len(fs) > PRESCORE_KEEP:
        keep = np.argsort(-_prescore(camera, ev, fs, Rs, camera.coarse[::4]))[:PRESCORE_KEEP]
        fs, Rs = fs[keep], Rs[keep]
    scores = _prescore(camera, ev, fs, Rs, camera.coarse)
    best, best_score = None, -1.0
    for i in np.argsort(-scores)[:SEARCH_KEEP]:
        done = _icp(camera, ev, fs[i], Rs[i], SEARCH_GATES)
        if done is None:
            continue
        f, R, A, scale = done
        fit = _fit(camera, ev, f, R, A, scale, 'search')
        if fit is None:
            continue
        score = fit.quality['precision']*fit.quality['recall']
        if score > best_score:
            best, best_score = fit, score
    return best


def _accepted(camera, fit):
    return fit is not None and _passes(fit.quality, SEARCH) and _two_directions(camera, fit.markings)


def search(camera, ev, level=True):
    """A fit with no prior (search above), or None: the line pairs first, then, when they give no accepted fit and
    level is set, the single lines with a level horizon (level_hypotheses: several times slower)."""
    if ev.count < 40:
        return None
    lines = detect_lines(ev.paint)
    if not lines:
        return None
    if len(lines) >= 2:
        hyp = hypotheses(camera, lines, ev.sx, ev.sy, ev.ox, ev.oy)
        if hyp:
            fit = _best(camera, ev, np.array([h[0] for h in hyp]), np.stack([h[1] for h in hyp]))
            if _accepted(camera, fit):
                return fit
    if not level:
        return None
    fs, Rs = level_hypotheses(camera, lines, ev.sx, ev.sy, ev.ox, ev.oy)
    if not len(fs):
        return None
    fit = _best(camera, ev, fs, Rs, staged=True)
    return fit if _accepted(camera, fit) else None


def challenger_wins(camera, challenger, holding):
    """Does a search's fit replace the fit a chain of snaps holds? A snap only looks a few mask pixels around its prior,
    so a chain can follow a wrong view its paint half confirms: BAR-RMA 87:27-87:48, the near touchline and the halfway
    line on paint, the centre circle drawn above its paint (precision x recall .20; a fresh search there .38, on the
    circle). The search wins when it explains the paint clearly better (CHALLENGE_MARGIN) and shows another view."""
    if challenger is None or holding is None:
        return False
    a = challenger.quality['precision']*challenger.quality['recall']
    b = holding.quality['precision']*holding.quality['recall']
    return a >= b+CHALLENGE_MARGIN and shift_px(holding.H, challenger.H, camera.width, camera.height) > camera.challenge_shift


# ---------- the camera place itself ----------
def refine_place(camera, frames, rounds=(12, 8, 6, 4, 3)+(2,)*15):
    """The camera place that fits many frames' paint at once (each frame with its own focal length and rotation): frames
    [(Evidence, focal, R)] fitted at `camera`'s place; alternating per-frame ICP steps and a joint Gauss-Newton step of
    the place with the frames' parameters eliminated (Schur complement). Returns (MatchCamera, per-frame precision) or
    None. Measured on BAR-RMA: the consensus place of the midfield anchors (56.0, 115.0, 29.5 m high) moves to (55.9,
    111.6, 27.8) on 30 or 60 frames alike once 20 rounds are run (8 rounds stop on the way, 112.4 and 28.6), the frames'
    median precision .67 -> .74, in .3-.5 s; by eye the markings lie on the paint at full resolution."""
    C = camera.C.copy()
    per = [[math.log(f), np.zeros(3), R] for ev, f, R in frames]
    W, H = camera.width, camera.height

    def proj(Cc, pf, pts, ev):
        R = rodrigues(pf[1]) @ pf[2]
        X = (np.c_[pts, np.zeros(len(pts))]-Cc) @ R.T
        z = X[:, 2]
        ok = z > 1e-6
        zs = np.where(ok, z, 1.0)
        f = math.exp(pf[0])
        return f*X[:, 0]/zs+W/2, f*X[:, 1]/zs+H/2, ok

    def correspond(Cc, pf, ev, gate):
        u, v, ok = proj(Cc, pf, camera.world, ev)
        ok &= np.isfinite(u) & np.isfinite(v)
        um, vm = np.where(ok, u*ev.sx-ev.ox, -10), np.where(ok, v*ev.sy-ev.oy, -10)
        inside = ok & (um >= 1) & (um < ev.mw-2) & (vm >= 1) & (vm < ev.mh-2)
        ui, vi = np.clip(np.rint(um).astype(np.int64), 0, ev.mw-1), np.clip(np.rint(vm).astype(np.int64), 0, ev.mh-1)
        use = np.flatnonzero(inside & (ev.D[vi, ui] <= gate))
        q = (ev.nearest[vi[use], ui[use]]+[ev.ox, ev.oy])/[ev.sx, ev.sy]
        u2, v2, _ = proj(Cc, pf, camera.world[use]+camera.tangent[use]*.05, ev)
        tx, ty = u2-u[use], v2-v[use]
        nrm = np.hypot(tx, ty)+1e-12
        return use, q, np.c_[-ty/nrm, tx/nrm]

    def residuals(Cc, pf, use, q, n, ev):
        u, v, _ = proj(Cc, pf, camera.world[use], ev)
        return n[:, 0]*(u-q[:, 0])+n[:, 1]*(v-q[:, 1])

    def bumped(pf, j, h):
        if j == 0:
            return [pf[0]+h, pf[1], pf[2]]
        w = pf[1].copy()
        w[j-1] += h
        return [pf[0], w, pf[2]]

    for gate in rounds:
        S, g, blocks = np.zeros((3, 3)), np.zeros(3), []
        for i, (ev, _, _) in enumerate(frames):
            use, q, n = correspond(C, per[i], ev, gate)
            if len(use) < 20:
                blocks.append(None)
                continue
            r0 = residuals(C, per[i], use, q, n, ev)
            w = 1/(1+(r0/max(2.0, gate))**2)
            Jp = np.empty((len(use), 4))
            for j in range(4):
                Jp[:, j] = (residuals(C, bumped(per[i], j, 1e-6), use, q, n, ev)-r0)/1e-6
            Js = np.empty((len(use), 3))
            for j in range(3):
                dC = np.zeros(3)
                dC[j] = 1e-4
                Js[:, j] = (residuals(C+dC, per[i], use, q, n, ev)-r0)/1e-4
            App = Jp.T @ (Jp*w[:, None])+np.eye(4)*1e-6
            Aps = Jp.T @ (Js*w[:, None])
            bp, bs = -Jp.T @ (w*r0), -Js.T @ (w*r0)
            inv = np.linalg.inv(App)
            S += Js.T @ (Js*w[:, None])-Aps.T @ inv @ Aps
            g += bs-Aps.T @ inv @ bp
            blocks.append((inv, Aps, bp))
        if not any(b is not None for b in blocks):
            return None
        try:
            dC = np.clip(np.linalg.solve(S+np.eye(3)*1e-6, g), -2.0, 2.0)
        except np.linalg.LinAlgError:
            return None
        for i, b in enumerate(blocks):
            if b is None:
                continue
            inv, Aps, bp = b
            dp = np.clip(inv @ (bp-Aps @ dC), -.1, .1)
            per[i] = [per[i][0]+dp[0], per[i][1]+dp[1:], per[i][2]]
        C = C+dC
        if not np.isfinite(C).all():
            return None
    out = MatchCamera(C[0], C[1], -C[2], W, H, camera.size)
    precision = []
    for i, (ev, _, _) in enumerate(frames):
        R = rodrigues(per[i][1]) @ per[i][2]
        precision.append(quality(out, math.exp(per[i][0]), R, ev)['precision'])
    return out, precision
