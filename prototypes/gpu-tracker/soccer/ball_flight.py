"""Where the match ball can be, and the ball in the air: the pitch registration together with the camera's place.

The registration gives every frame a homography H from the pitch (metres: x along the length, y from the far touchline
to the near one) to the picture. With the place the camera stands, C = (cx, cy, height above the pitch), H is the whole
camera: in camera_fit.py's world (z down, a point h metres up has z = -h) its 3x4 projection is

    P = [h1 | h2 | n / height | h3],   n = H (cx, cy, 1)

(n is where the vertical through the camera's foot vanishes in the picture; P C = 0 for any pinhole camera, so nothing
about the lens is assumed). A point h metres above the pitch point (x, y) is seen at H (x, y, 1) - (h / height) n, and
the sight line of a pixel crosses the height h at the pitch point G + (h / height)(N - G): G where it meets the pitch,
N = (cx, cy) the camera's foot. Checked on the stored registrations: the camera each frame's H implies (square pixels,
principal point at the centre) is the place the run's discovery found (BAR-RMA and the amateur Veo match exactly,
CAN-ISL within a metre); where no place is known, camera_place estimates it from the homographies the same way.

Where the ball can be (Camera.outside): a pixel can show the match ball only if its sight line passes over the field
(its lines widened by MARGIN_M: a throw-in, a ball just out) somewhere between the grass and ZMAX metres up. The metres
it misses that field by at every such height is `miss`; the lowest height at which it is over the field is `lift`. From
a camera on one side: below the near touchline (benches, photographers, the near stands, a watermark in a corner of the
picture) the sight line only gets farther from the field as it rises, so nothing there is the ball in play; above the
far touchline (boards, the far stands) it comes back over the field when high enough: only a ball in the air, at least
`lift` metres up.

The ball in the air (Flight, fit, judge): a kicked ball flies under gravity, air drag (-k |v| v, k = rho Cd A / 2m
~.013 per metre) and spin (the Magnus push |v| (w x v): a curled corner, a floated long ball), integrated by RK4. With
the cameras known, its sightings in the picture fix its flight in metres: a single camera cannot tell near and slow from
far and fast, but only one of them falls at 9.81 m/s^2. The fit starts from linear least squares with the drag
simplified to slowing the launch velocity alone, then Levenberg-Marquardt on the pixel errors with the drag and spin held
to their priors (sightings far off the flight down-weighted); judge() says whether the result is a ball in the air.
"""
import math

import numpy as np

from . import field

MARGIN_M = 3.0      # the field's lines widened by this much: a throw-in, a ball just out, a corner taker's run-up
ZMAX = 30.0         # metres: the highest a ball in play goes (the top of a goal kick: ~20-25 m)
TRUST = .5          # a frame's registration confidence from which its camera is used (ball_path.TRUSTED)
G = 9.81            # m/s^2
MIN_HEIGHT_M = 2.0  # a camera lower than this cannot be placed from its homographies (camera_place)


class Camera:
    """One frame's camera: H (pitch metres -> picture pixels, oriented: the ground in front at positive depth) and the
    place the camera stands, (cx, cy, height above the pitch)."""
    __slots__ = ('H', 'Hi', 'place', 'n')

    def __init__(self, H, place):
        self.H = np.asarray(H, np.float64)
        self.Hi = np.linalg.inv(self.H)
        self.place = (float(place[0]), float(place[1]), float(place[2]))
        self.n = self.H @ np.array([self.place[0], self.place[1], 1.0])   # the camera's foot, seen in the picture

    def project(self, xyh):
        """Pixels (k, 2) and depth (k,) of points (x, y, height) (k, 3); depth > 0 in front of the camera."""
        p = np.asarray(xyh, np.float64).reshape(-1, 3)
        q = p[:, :2] @ self.H[:, :2].T+self.H[:, 2]-p[:, 2:3]*(self.n/self.place[2])
        w = q[:, 2]
        safe = np.where(np.abs(w) < 1e-12, 1e-12, w)
        return q[:, :2]/safe[:, None], w

    def rows(self):
        """The 3x4 projection of (x, y, height, 1)."""
        return np.c_[self.H[:, 0], self.H[:, 1], -self.n/self.place[2], self.H[:, 2]]

    def sight(self, px):
        """For pixels (k, 2): G (k, 2), where each sight line meets the pitch's plane (behind the camera for a pixel above
        the horizon), and whether it looks down (meets the pitch in front of the camera)."""
        q = np.c_[np.asarray(px, np.float64).reshape(-1, 2), np.ones(len(px))] @ self.Hi.T
        w = q[:, 2]
        w = np.where(np.abs(w) < 1e-12, np.where(w < 0, -1e-12, 1e-12), w)
        return q[:, :2]/w[:, None], w > 0

    def at_height(self, px, h):
        """Pitch points (k, 2) under the pixels' sight lines at height h (metres, one value or (k,))."""
        G_, _ = self.sight(px)
        N = np.array(self.place[:2])
        h = np.asarray(h, np.float64).reshape(-1, 1) if np.ndim(h) else float(h)
        return G_+(h/self.place[2])*(N-G_)

    def outside(self, px, size, margin=MARGIN_M, zmax=ZMAX):
        """(miss, lift) for pixels (k, 2): metres by which each sight line misses the field widened by `margin` at
        every height from 0 to `zmax` (0 when it passes over it), and the lowest height at which it is over that field
        (inf when never). `size`: (length, width) or a field.PitchSize."""
        px = np.asarray(px, np.float64).reshape(-1, 2)
        k = len(px)
        if not k:
            return np.zeros(0), np.zeros(0)
        L, Wd = (size.length, size.width) if hasattr(size, 'length') else size
        G_, down = self.sight(px)
        cx, cy, hc = self.place
        N = np.array([cx, cy])
        lo = np.where(down, 0.0, hc*(1+1e-9))                     # a sight line looking up is above the camera's height
        hi = np.where(down, min(zmax, hc*(1-1e-9)), zmax)
        valid = hi >= lo
        beta = (N-G_)/hc                                          # pitch metres per metre of height
        a, b = np.full(k, -np.inf), np.full(k, np.inf)
        with np.errstate(divide='ignore', invalid='ignore'):
            for axis, top in ((0, L), (1, Wd)):
                g, s = G_[:, axis], beta[:, axis]
                flat = np.abs(s) < 1e-12
                t1, t2 = (-margin-g)/np.where(flat, 1.0, s), (top+margin-g)/np.where(flat, 1.0, s)
                inside = (g >= -margin) & (g <= top+margin)
                a = np.maximum(a, np.where(flat, np.where(inside, -np.inf, np.inf), np.minimum(t1, t2)))
                b = np.minimum(b, np.where(flat, np.where(inside, np.inf, -np.inf), np.maximum(t1, t2)))
        a, b = np.maximum(a, lo), np.minimum(b, hi)
        over = valid & (a <= b)
        lift = np.where(over, a, np.inf)
        steps = np.linspace(0.0, 1.0, 41)[None, :]
        hs = lo[:, None]+np.where(valid, hi-lo, 0.0)[:, None]*steps
        x = G_[:, 0:1]+hs*beta[:, 0:1]
        y = G_[:, 1:2]+hs*beta[:, 1:2]
        dx = np.maximum(np.maximum(-margin-x, x-(L+margin)), 0.0)
        dy = np.maximum(np.maximum(-margin-y, y-(Wd+margin)), 0.0)
        miss = np.where(over, 0.0, np.where(valid, np.min(np.hypot(dx, dy), axis=1), np.inf))
        return miss, lift


def implied_camera(H, width, height):
    """(focal px, (cx, cy, height above the pitch)) of the pinhole camera with square pixels and the principal point at
    the picture's centre closest to H (pitch metres -> pixels), or None."""
    H = np.asarray(H, np.float64).reshape(3, 3)
    T = np.array([[1.0, 0, -width/2], [0, 1.0, -height/2], [0, 0, 1.0]])
    Hc = T @ H
    a, b, c = Hc[:, 0], Hc[:, 1], Hc[:, 2]
    c1, d1 = a[0]*b[0]+a[1]*b[1], a[2]*b[2]              # r1 . r2 = 0
    c2, d2 = a[0]**2+a[1]**2-b[0]**2-b[1]**2, a[2]**2-b[2]**2   # |r1| = |r2|
    den = c1*c1+c2*c2
    if den <= 0:
        return None
    u = -(c1*d1+c2*d2)/den                                # 1 / f^2
    if not (u > 0 and math.isfinite(u)):
        return None
    f = 1/math.sqrt(u)
    Ki = np.diag([1/f, 1/f, 1.0])
    r1, r2, t = Ki @ a, Ki @ b, Ki @ c
    lam = (np.linalg.norm(r1)+np.linalg.norm(r2))/2
    if lam <= 0:
        return None
    for s in (1.0, -1.0):
        R = np.stack([s*r1/lam, s*r2/lam, np.cross(s*r1/lam, s*r2/lam)], 1)
        U, _, Vt = np.linalg.svd(R)
        R = U @ Vt
        C = -R.T @ (s*t/lam)
        if C[2] < 0:                                      # z down: above the pitch
            return f, (float(C[0]), float(C[1]), float(-C[2]))
    return None


def camera_place(homographies, width, height, min_frames=5):
    """The place (cx, cy, height) a camera stands, from the homographies of many frames (the median of what each
    implies), or None when too few agree."""
    got = []
    for H in homographies:
        if H is None:
            continue
        c = implied_camera(H, width, height)
        if c is not None:
            got.append(c[1])
    if len(got) < min_frames:
        return None
    a = np.array(got)
    med = np.median(a, axis=0)
    spread = np.median(np.abs(a-med), axis=0)
    if med[2] < MIN_HEIGHT_M or spread[2] > max(2.0, .25*med[2]) or max(spread[0], spread[1]) > max(5.0, .2*float(np.hypot(med[0], med[1]))):
        return None
    return float(med[0]), float(med[1]), float(med[2])


class Geometry:
    """The cameras of a stretch of frames (None where the registration is not trusted), their registration confidences
    and the pitch size (length, width)."""

    def __init__(self, cameras, size, confidence=None):
        self.cameras = list(cameras)
        self.size = _size(size)
        self.confidence = list(confidence) if confidence is not None else [None if c is None else 1.0 for c in self.cameras]

    @classmethod
    def build(cls, homographies, confidences, size, place=None, width=None, height=None, trust=TRUST):
        """From per-frame homographies (pitch metres -> pixels, 3x3 or 9 numbers, or None) and their confidences. The
        camera's place is `place` (x, y, height) when given, else estimated from the trusted homographies (width and
        height of the picture needed). None when no place can be had."""
        Hs = []
        for H, c in zip(homographies, confidences):
            if H is None or c is None or not c >= trust:
                Hs.append(None)
                continue
            H = np.asarray(H, np.float64).reshape(3, 3)
            Hs.append(field.orient(H, width, height) if width is not None and height is not None else
                      (H if np.isfinite(H).all() and abs(np.linalg.det(H)) >= 1e-15 else None))
        if place is None:
            if width is None or height is None:
                return None
            good = [H for H in Hs if H is not None]
            place = camera_place(good[::max(1, len(good)//400)], width, height)
            if place is None:
                return None
        cams = []
        for H in Hs:
            try:
                cams.append(Camera(H, place) if H is not None else None)
            except np.linalg.LinAlgError:
                cams.append(None)
        return cls(cams, size, [float(c) if cam is not None else None for cam, c in zip(cams, confidences)])

    def outside(self, i, px, margin=MARGIN_M, zmax=ZMAX):
        cam = self.cameras[i] if 0 <= i < len(self.cameras) else None
        if cam is None:
            return None
        return cam.outside(px, self.size, margin, zmax)


# ---------- the ball in the air ----------

DRAG_K = .013                   # per metre: rho Cd A / 2m of a football in flight (Cd ~.25, past its drag crisis)
DRAG_SD, DRAG_RANGE = .006, (.004, .035)
SPIN_SD, SPIN_MAX = .006, .02   # per metre: the Magnus acceleration |v| (w x v); a hard-curled ball (C_L ~.3) ~.016
STEP_S = .1                     # seconds: the integration step (RK4 and cubic Hermite between steps: within a millimetre of
                                # a 1 ms integration over a 2 s long ball, test_ball_flight)
SIGMA_PX = 1.5                  # pixels: how well a sighting places the ball
HUBER_PX = 3.0                  # a sighting farther than this from the flight counts less (a wrong peak in a run)
BALL_R = .11                    # metres: the ball's radius (the height of its centre on the grass)
LOFT_M = 2.0                    # a flight that never gets this high is a ball along the ground or a little hop
RMS_PX = 3.0                    # the largest reprojection error of a flight's sightings
FLOOR_M = -.3                   # how far under the grass a fitted flight may dip (the fit's own error)
SPEED_MAX = 38.0                # m/s: the fastest ball (ball_track.MAX_SPEED)
OFF_M = MARGIN_M+5.0            # a flight farther than this beyond the field's lines is not the ball in play


def _accel(v, k, w):
    """Accelerations (B, 3) of balls moving at v (B, 3) (m/s, height up): gravity, drag -k |v| v, spin |v| (w x v)."""
    s = np.sqrt(v[:, 0]*v[:, 0]+v[:, 1]*v[:, 1]+v[:, 2]*v[:, 2])
    a = np.empty_like(v)
    a[:, 0] = s*(w[:, 1]*v[:, 2]-w[:, 2]*v[:, 1]-k*v[:, 0])
    a[:, 1] = s*(w[:, 2]*v[:, 0]-w[:, 0]*v[:, 2]-k*v[:, 1])
    a[:, 2] = s*(w[:, 0]*v[:, 1]-w[:, 1]*v[:, 0]-k*v[:, 2])-G
    return a


def _march(p, v, k, w, n, h):
    """n RK4 steps of h seconds (negative: back in time) from positions p and velocities v (B, 3): (n+1, B, 3) each."""
    P = np.empty((n+1,)+p.shape)
    V = np.empty_like(P)
    P[0], V[0] = p, v
    for i in range(n):
        a1 = _accel(v, k, w)
        v2 = v+.5*h*a1
        a2 = _accel(v2, k, w)
        v3 = v+.5*h*a2
        a3 = _accel(v3, k, w)
        v4 = v+h*a3
        a4 = _accel(v4, k, w)
        p = p+h/6*(v+2*v2+2*v3+v4)
        v = v+h/6*(a1+2*a2+2*a3+a4)
        P[i+1], V[i+1] = p, v
    return P, V


def simulate(t0, p0, v0, k, w, times, step=STEP_S):
    """Positions and velocities (B, n, 3) at `times` (n,) of B flights at p0 (B, 3) with velocity v0 (B, 3) at time t0,
    drag k (B,) and spin w (B, 3): RK4 on a grid from t0 both ways, cubic Hermite between its nodes."""
    times = np.atleast_1d(np.asarray(times, np.float64))
    p0 = np.atleast_2d(np.asarray(p0, np.float64))
    v0 = np.atleast_2d(np.asarray(v0, np.float64))
    B = len(p0)
    k = np.broadcast_to(np.asarray(k, np.float64).reshape(-1), (B,))
    w = np.broadcast_to(np.asarray(w, np.float64).reshape(-1, 3), (B, 3))
    t0 = float(t0)
    nf = max(1, int(math.ceil((float(times.max())-t0)/step-1e-9)))
    nb = max(1, int(math.ceil((t0-float(times.min()))/step-1e-9)))
    Pf, Vf = _march(p0, v0, k, w, nf, step)
    Pb, Vb = _march(p0, v0, k, w, nb, -step)
    P = np.concatenate([Pb[:0:-1], Pf])                     # nodes t0 - nb step ... t0 + nf step
    V = np.concatenate([Vb[:0:-1], Vf])
    u = (times-(t0-nb*step))/step
    i = np.clip(np.floor(u).astype(int), 0, len(P)-2)
    s = (u-i)[:, None, None]
    s2, s3 = s*s, s*s*s
    X = (2*s3-3*s2+1)*P[i]+(s3-2*s2+s)*step*V[i]+(3*s2-2*s3)*P[i+1]+(s3-s2)*step*V[i+1]
    Vt = (6*s2-6*s)*(P[i]-P[i+1])/step+(3*s2-4*s+1)*V[i]+(3*s2-2*s)*V[i+1]
    return X.transpose(1, 0, 2), Vt.transpose(1, 0, 2)


class Flight:
    """A ball in flight: at p0 = (x, y, height) with velocity v0 (m/s) at time t0, under gravity, drag k (per metre)
    and spin w (per metre: the Magnus acceleration |v| (w x v)). A fitted one has its sightings' count `n`, their time
    `span` and their reprojection error `rms` (pixels)."""
    __slots__ = ('t0', 'p0', 'v0', 'k', 'w', 'rms', 'n', 'span')

    def __init__(self, t0, p0, v0, k=DRAG_K, w=(0.0, 0.0, 0.0), rms=None, n=0, span=None):
        self.t0 = float(t0)
        self.p0 = np.array(p0, np.float64).reshape(3)
        self.v0 = np.array(v0, np.float64).reshape(3)
        self.k = float(k)
        self.w = np.array(w, np.float64).reshape(3)
        self.rms, self.n = rms, n
        self.span = (self.t0, self.t0) if span is None else (float(span[0]), float(span[1]))

    def state(self, t):
        """Positions and velocities (k, 3) at time(s) t."""
        X, V = simulate(self.t0, self.p0[None], self.v0[None], [self.k], self.w[None], t)
        return X[0], V[0]

    def at(self, t):
        """(x, y, height) at time(s) t: (k, 3)."""
        return self.state(t)[0]

    def top(self, lo=None, hi=None):
        """(time, height) of the highest point between lo and hi (the sightings' span by default)."""
        lo = self.span[0] if lo is None else float(lo)
        hi = self.span[1] if hi is None else float(hi)
        ts = np.linspace(lo, hi, max(2, int(math.ceil((hi-lo)/.01))+1))
        h = self.at(ts)[:, 2]
        j = int(np.argmax(h))
        return float(ts[j]), float(h[j])

    def grounded(self, limit=3.0):
        """(launch, landing): the last time before the span and the first after it at which the ball is down (its centre
        at BALL_R), looked for up to `limit` seconds away; None for one not found."""
        lo, hi = self.span
        out = []
        for ts in (np.arange(lo, lo-limit, -.01), np.arange(hi, hi+limit, .01)):
            h = self.at(ts)[:, 2]
            down = np.nonzero(h <= BALL_R)[0]
            out.append(float(ts[down[0]]) if len(down) else None)
        return tuple(out)


def _size(size):
    if size is None:
        return None
    return (float(size.length), float(size.width)) if hasattr(size, 'length') else (float(size[0]), float(size[1]))


def _rows(cameras):
    return np.stack([c.rows() for c in cameras])


def _pixels(X, P):
    """Pixels (..., n, 2) and depths (..., n) of points X (..., n, 3) (x, y, height) seen through P (n, 3, 4)."""
    q = np.einsum('nij,...nj->...ni', P[:, :, :3], X)+P[:, :, 3]
    d = q[..., 2]
    safe = np.where(np.abs(d) < 1e-12, 1e-12, d)
    return q[..., :2]/safe[..., None], d


def _tau(dt, ku):
    """The drag-slowed time ln(1 + K v0 dt) / (K v0), also before t0 (the ball was faster then); held finite where the
    formula would blow up (more than 1 / (K v0) seconds before t0: far beyond any kick)."""
    return np.log1p(np.maximum(ku*np.asarray(dt, np.float64), -.95))/ku


def _linear(times, px, P, t0, k=DRAG_K, rounds=3):
    """(p0, v0) of a flight through the sightings with drag taken as slowing the launch velocity alone:
    p0 + v0 ln(1 + k |v0| dt) / (k |v0|), less g dt^2 / 2 in height (linear in p0, v0 for a fixed |v0|: least squares on
    the projection equations scaled to pixels, |v0| refreshed between rounds); the start of the full fit. None when the
    sightings do not fix it."""
    dt = times-t0
    speed, depth = 15.0, np.ones(len(times))
    E = px[:, :, None]*P[:, 2:3, :]-P[:, :2, :]               # (n, 2, 4): E . (x, y, h, 1) = 0
    sol = None
    for _ in range(rounds):
        tau = _tau(dt, k*speed)
        s = (1/np.maximum(np.abs(depth), 1e-12))[:, None]
        A = np.concatenate([E[:, :, :3], E[:, :, :3]*tau[:, None, None]], axis=2)*s[:, :, None]
        b = -(E[:, :, 3]+E[:, :, 2]*(-.5*G*dt*dt)[:, None])*s
        try:
            sol, _, rank, _ = np.linalg.lstsq(A.reshape(-1, 6), b.reshape(-1), rcond=None)
        except np.linalg.LinAlgError:
            return None
        if rank < 6 or not np.isfinite(sol).all():
            return None
        X = sol[None, :3]+tau[:, None]*sol[None, 3:]
        X[:, 2] -= .5*G*dt*dt
        depth = _pixels(X, P)[1]
        speed = max(1.0, float(np.linalg.norm(sol[3:])))
    return sol[:3], sol[3:]


_PRIOR_MU = np.r_[DRAG_K, 0.0, 0.0, 0.0]
_PRIOR_SD = np.r_[DRAG_SD, SPIN_SD, SPIN_SD, SPIN_SD]
_LO = np.r_[-150.0, -150.0, -5.0, [-60.0]*3, DRAG_RANGE[0], [-SPIN_MAX]*3]     # a search that runs off stays finite
_HI = np.r_[260.0, 220.0, 60.0, [60.0]*3, DRAG_RANGE[1], [SPIN_MAX]*3]
_STEPS = np.r_[[1e-4]*6, [1e-6]*4]


def _refine(theta, t0, times, px, P, base, size, ground=None, rounds=2, iterations=8):
    """Levenberg-Marquardt on theta = (x, y, h, vx, vy, vz, k, wx, wy, wz): the sightings' pixel errors (a sighting
    farther than HUBER_PX from the flight down-weighted between rounds), drag and spin held to their priors, the ball
    kept out of the grass and near the field, and on it (at BALL_R) at the `ground` sightings."""
    down = np.nonzero(ground)[0] if ground is not None else np.zeros(0, int)

    def resid(Th, wt):
        X, _ = simulate(t0, Th[:, :3], Th[:, 3:6], Th[:, 6], Th[:, 7:], times)
        q, d = _pixels(X, P)
        e = np.where((d > 0)[..., None], (q-px)/SIGMA_PX, 1e3)*np.sqrt(wt)[None, :, None]
        parts = [e.reshape(len(Th), -1), (Th[:, 6:]-_PRIOR_MU)/_PRIOR_SD, np.minimum(X[..., 2]-FLOOR_M, 0.0)/.05,
                 (X[:, down, 2]-BALL_R)/.03]
        if size is not None:
            dx = np.maximum(np.maximum(-OFF_M-X[..., 0], X[..., 0]-(size[0]+OFF_M)), 0.0)
            dy = np.maximum(np.maximum(-OFF_M-X[..., 1], X[..., 1]-(size[1]+OFF_M)), 0.0)
            parts.append(np.hypot(dx, dy)/.5)
        r = np.concatenate(parts, axis=1)
        return np.where(np.isfinite(r), np.clip(r, -1e6, 1e6), 1e6)

    wt = base.copy()
    for _ in range(rounds):
        r = resid(theta[None], wt)[0]
        cost, lam = float(r @ r), 1e-3
        for _ in range(iterations):
            R = resid(theta[None]+np.vstack([np.zeros(10), np.diag(_STEPS)]), wt)
            J = (R[1:]-R[0]).T/_STEPS
            A, g = J.T @ J, J.T @ R[0]
            moved = None
            for _ in range(5):
                try:
                    delta = np.linalg.solve(A+lam*np.diag(np.diag(A)+1e-12), -g)
                except np.linalg.LinAlgError:
                    lam *= 10
                    continue
                cand = np.clip(theta+delta, _LO, _HI)
                rc = resid(cand[None], wt)[0]
                cc = float(rc @ rc)
                if cc < cost:
                    moved = float(np.abs(cand[:6]-theta[:6]).max())
                    theta, cost, lam = cand, cc, max(lam/4, 1e-9)
                    break
                lam *= 6
            if moved is None or moved < 1e-4:
                break
        X, _ = simulate(t0, theta[None, :3], theta[None, 3:6], theta[None, 6], theta[None, 7:], times)
        q, d = _pixels(X[0], P)
        err = np.where(d > 0, np.hypot(q[:, 0]-px[:, 0], q[:, 1]-px[:, 1]), np.inf)
        wt = base*np.where(err <= HUBER_PX, 1.0, HUBER_PX/np.maximum(err, 1e-9))
    return theta


def fit(times, pixels, cameras, t0=None, weights=None, size=None, ground=None, start=None, screen=None):
    """The flight whose pictures best match the sightings `pixels` (n, 2) at `times` (n,) by `cameras` (n Camera), or
    None (fewer than 4 sightings, or ones that do not fix a flight). Its `rms` is the reprojection error (pixels) of all
    the sightings; `size` (the pitch) keeps the fit near the field; `ground` (n bools) marks sightings of the ball down on
    the grass: the kick, a bounce. One camera alone leaves a spinning ball's distance loose (nearer and held up by spin
    looks like farther and falling freely: test_ball_flight measures ~2% of the distance); a ground sighting pins it.
    `start`: a flight to start from (a refit with more sightings) instead of the linear solution; `screen` (px): give up
    (None) when the linear solution misses the sightings by more than this or never gets 1 m up (no flight is near)."""
    times = np.asarray(times, np.float64)
    px = np.asarray(pixels, np.float64).reshape(-1, 2)
    if len(times) < 4 or len(times) != len(px):
        return None
    P = _rows(cameras)
    if start is not None:
        t0 = start.t0
        theta = np.r_[start.p0, start.v0, start.k, start.w]
    else:
        t0 = float(times.min()) if t0 is None else float(t0)
        init = _linear(times, px, P, t0)
        if init is None:
            return None
        theta = np.r_[init[0], init[1], DRAG_K, 0.0, 0.0, 0.0]
        if screen is not None:
            X = init[0][None]+_tau(times-t0, DRAG_K*max(1.0, float(np.linalg.norm(init[1]))))[:, None]*init[1][None]
            X[:, 2] -= .5*G*(times-t0)**2
            q, d = _pixels(X, P)
            if (d <= 0).any() or X[:, 2].max() < 1.0 or math.sqrt(float(np.mean(np.sum((q-px)**2, axis=1)))) > screen:
                return None
    base = np.ones(len(times)) if weights is None else np.asarray(weights, np.float64)
    theta = _refine(np.clip(theta, _LO, _HI), t0, times, px, P, base, _size(size), ground)
    flight = Flight(t0, theta[:3], theta[3:6], theta[6], theta[7:], n=len(times),
                    span=(float(times.min()), float(times.max())))
    r = residuals(flight, times, px, cameras)
    flight.rms = float(math.sqrt(float(np.mean(r*r)))) if np.isfinite(r).all() else math.inf
    return flight


def judge(flight, size=None, lo=None, hi=None):
    """None when `flight` is a ball in the air between lo and hi (its sightings' span by default); else why not: 'rms'
    (its sightings are off it), 'low' (never LOFT_M up: a ball along the ground), 'under' (through the grass), 'high'
    (above ZMAX), 'fast' (faster than SPEED_MAX) or 'off' (far off the field)."""
    if flight is None or flight.rms is None or not flight.rms <= RMS_PX:
        return 'rms'
    lo = flight.span[0] if lo is None else float(lo)
    hi = flight.span[1] if hi is None else float(hi)
    ts = np.linspace(lo, hi, max(3, int(math.ceil((hi-lo)/.02))+1))
    X, V = flight.state(ts)
    if X[:, 2].max() < LOFT_M:
        return 'low'
    if X[:, 2].min() < FLOOR_M:
        return 'under'
    if X[:, 2].max() > ZMAX:
        return 'high'
    if np.linalg.norm(V, axis=1).max() > SPEED_MAX:
        return 'fast'
    sz = _size(size)
    if sz is not None:
        dx = np.maximum(np.maximum(-OFF_M-X[:, 0], X[:, 0]-(sz[0]+OFF_M)), 0.0)
        dy = np.maximum(np.maximum(-OFF_M-X[:, 1], X[:, 1]-(sz[1]+OFF_M)), 0.0)
        if (np.hypot(dx, dy) > 0).any():
            return 'off'
    return None


def residuals(flight, times, pixels, cameras):
    """Pixel distances (n,) between the flight's pictures at `times` and `pixels` (inf where it is behind a camera)."""
    q, d = _pixels(flight.at(times), _rows(cameras))
    px = np.asarray(pixels, np.float64).reshape(-1, 2)
    return np.where(d > 0, np.hypot(q[:, 0]-px[:, 0], q[:, 1]-px[:, 1]), np.inf)


def pictures(flight, times, cameras):
    """Where the flight is seen at `times` by `cameras`: pixels (n, 2) and whether in front of each camera (n,)."""
    q, d = _pixels(flight.at(times), _rows(cameras))
    return q, d > 0


# ---------- flights among the detector's peaks ----------

SEED_P = .3            # a peak this sure can start a run
RUN_GAP = 3            # frames a run may skip
RUN_MIN = 8            # sightings a stretch of a run needs before a flight is fitted to it
GATE_PX = 6.0          # how far (px per 1080 rows) a peak may be from a run's forecast, plus GATE_SHARE of its move
GATE_SHARE = .25
JUMP_PX = 160.0        # px per 1080 rows: the farthest a run's second sighting may be from its first, per frame
SHADOW_SPEED = 10.0    # m/s: a stretch whose ground shadow (its peaks through the pitch homography) never moves this fast
                       # is a ball at rest, dribbled or passed softly: no flight is looked for in it
SHADOW_FAST = 35.0     # m/s: a shadow this fast is no ball along the ground
SHADOW_ACCEL = 8.0     # m/s^2: a ball along the ground slows by ~1-3 m/s^2 in a straight line; the shadow of one in the air
                       # speeds up, slows and turns far more (its height changes how far the sight line reaches)
SHADOW_RMS_M = 1.0     # metres: a shadow that no steady speed-up or slow-down follows this closely is no ball on the grass
WINDOW = 12            # sightings per stretch of a run tried as a flight
MEMBER_PX = 6.0        # a peak within this (px per 1080 rows) or 3x the flight's error of its picture is a sighting of it
EXTEND_S = 1.5         # seconds beyond its sightings a flight is followed (no farther than its launch and landing)
ROUNDS = 16            # rounds of following a flight to more peaks and fitting it again
GROW_S = .25           # seconds beyond its sightings a flight is followed per round: its picture is surest near them, so
                       # it grows outward a little at a time, fitted again each time (a fit to a third of a second of a
                       # flight foretells the rest of it a few px off, more the farther from its sightings)
GROW_PX_S = 40.0       # px per 1080 rows per second beyond its sightings added to the member gate
ANCHOR_SLACK_PX = .5   # a sighting at a player's feet is tied to the grass when the fit then misses by at most this more
CONTRA_S = .2          # seconds: the ends of a flight's time in the air (launch, landing) a sighting off it may fall in
CONTRA_PX = 24.0       # px per 1080 rows: a sighting of the run this far from the flight's picture is a sighting off it
CONTRA_SHARE = .15     # a flight is no flight when the run it came from was seen off it on more than this share of the
                       # frames of its time in the air (and on more than CONTRA_MIN): while a ball is in the air every
                       # sighting of it is on its arc (or near it: a header or a deflection bends it), while a ball along
                       # the ground mistaken for the top of an arc (one camera cannot tell them apart over half a second)
                       # goes on being seen where the arc is not
CONTRA_MIN = 2
GROUND_S = .35         # a flight is seen leaving or reaching the grass: a sighting within this of its launch or landing
AIRTIME_SLACK = 1.35   # its time in the air is at most this times what gravity alone gives its height (2 sqrt(2 h / g):
                       # drag hardly changes it, backspin floats a long ball a little); a run along the ground fitted as
                       # the top of an arc floats for seconds
SCREEN_PX = 20.0       # px per 1080 rows: a stretch whose linear flight (ball_flight._linear) misses its peaks by more, or
                       # never gets 1 m up, is not fitted further (on the validation sets: 99 of 109 flights kept, 94% of
                       # the hopeless fits skipped)


def _runs(cands, times, T, breaks, scale):
    """Runs of peaks moving smoothly across the picture with the camera's motion taken out (T[i]: frame 0 -> frame i):
    each a list of (frame, peak index). cands[i]: [(x, y, p)] of frame i, the ones that may be in a run."""
    n = len(cands)
    ref = []
    for i, c in enumerate(cands):
        if c:
            q = np.c_[np.asarray([(x, y) for x, y, _ in c], np.float64), np.ones(len(c))] @ np.linalg.inv(T[i]).T
            ref.append(q/q[:, 2:3])
        else:
            ref.append(np.zeros((0, 3)))
    gate0, jump = GATE_PX*scale, JUMP_PX*scale
    active, done = [], []
    for i in range(n):
        if breaks[i]:
            done += active
            active = []
        keep = []
        for r in active:
            (done if i-r[-1][0] > RUN_GAP else keep).append(r)
        active = keep
        if not cands[i]:
            continue
        here = np.asarray([(x, y) for x, y, _ in cands[i]], np.float64)
        claims = []
        for ri, r in enumerate(active):
            last = r[-3:]
            q = np.stack([ref[f][k] for f, k in last]) @ T[i].T
            q = q[:, :2]/q[:, 2:3]
            ts = np.array([times[f] for f, _ in last])
            dt = times[i]-ts[-1]
            if len(last) == 1:
                pred, move = q[0], jump*(i-last[0][0])
                gate = move
            else:
                v = (q[-1]-q[-2])/max(1e-6, ts[-1]-ts[-2])
                pred = q[-1]+v*dt
                if len(last) == 3:
                    v0 = (q[1]-q[0])/max(1e-6, ts[1]-ts[0])
                    a = (v-v0)/max(1e-6, .5*(ts[2]-ts[0]))
                    pred = pred+.25*a*dt*dt          # half the forecast acceleration: three sightings' estimate is noisy
                move = float(np.hypot(*(pred-q[-1])))
                gate = gate0*(1+.5*(i-r[-1][0]-1))+GATE_SHARE*move
            d = np.hypot(here[:, 0]-pred[0], here[:, 1]-pred[1])
            for k in np.nonzero(d <= gate)[0]:
                claims.append((len(r) < 2, float(d[k]), ri, int(k)))
        claims.sort()
        runs_taken, peaks_taken = set(), set()
        for _, _, ri, k in claims:
            if ri in runs_taken or k in peaks_taken:
                continue
            active[ri].append((i, k))
            runs_taken.add(ri)
            peaks_taken.add(k)
        for k, (_, _, p) in enumerate(cands[i]):
            if k not in peaks_taken and p >= SEED_P:
                active.append([(i, k)])
    done += active
    return [r for r in done if len(r) >= RUN_MIN]


def _shadow_says_air(cams, px, ts, size):
    """Whether the peaks' ground shadows (where their sight lines meet the pitch) do what no ball along the ground does."""
    G_ = np.empty((len(cams), 2))
    for j, cam in enumerate(cams):
        g, down = cam.sight(px[j:j+1])
        if not down[0]:
            return True                                      # above the horizon: in the air or nothing
        G_[j] = g[0]
    miss, lift = cams[len(cams)//2].outside(px[len(cams)//2:len(cams)//2+1], size)
    if lift[0] > 0:
        return True                                          # only over the field above the grass
    tc = ts-ts.mean()
    A = np.c_[np.ones(len(ts)), tc, tc*tc]
    coef, *_ = np.linalg.lstsq(A, G_, rcond=None)
    rms = float(np.sqrt(np.mean(np.sum((A @ coef-G_)**2, axis=1))))
    speed = np.hypot(*(coef[1][:, None]+2*coef[2][:, None]*tc[None, :]))
    accel = 2*float(np.hypot(*coef[2]))
    if speed.max() < SHADOW_SPEED:
        return False
    return speed.max() > SHADOW_FAST or accel > SHADOW_ACCEL or rms > SHADOW_RMS_M


def find(peaks, times, T, breaks, geometry, floor=.15, at_feet=None, scale=1.0):
    """Flights among `peaks` (per frame [(x, y, p)], source px): runs of peaks moving smoothly across the picture
    (T[i]: camera motion frame 0 -> frame i; no run crosses a break) whose ground shadow does what no ball along the
    ground does, fitted (fit), judged (judge), followed to more peaks along their picture between launch and landing,
    and tied to the grass at a first or last sighting at a player's feet (at_feet(frame, x, y): the kick, a trap) when
    the pictures allow. Returns [{'flight', 'members': {frame: peak index}, 'anchors': [frames], 'free': rms}],
    no peak in two."""
    n = len(peaks)
    cams = geometry.cameras
    size = geometry.size
    cands = [[(x, y, p) for x, y, p in pk] for pk in peaks]
    usable = [[(x, y, p) if p >= floor else (x, y, -1.0) for x, y, p in c] for c in cands]
    seg = np.cumsum([1 if b else 0 for b in breaks])          # stretches between breaks
    runs = _runs([[q for q in c if q[2] >= floor] for c in cands], times, T, breaks, scale)
    # _runs indexes the peaks at or above the floor: back to indexes into peaks
    index = [[k for k, q in enumerate(c) if q[2] >= floor] for c in cands]
    runs = [[(f, index[f][k]) for f, k in r] for r in runs]
    runs.sort(key=len, reverse=True)
    taken = set()
    out = []
    tarr = np.asarray(times, np.float64)
    for whole in runs:
        r = [(f, k) for f, k in whole if cams[f] is not None]
        if len(r) < RUN_MIN:
            continue
        starts = [0] if len(r) <= WINDOW+4 else list(range(0, len(r)-WINDOW+1, WINDOW//2))
        for s0 in starts:
            win = r[s0:s0+(len(r) if len(starts) == 1 else WINDOW)]
            if sum((f, k) in taken for f, k in win) > len(win)//2:
                continue
            win = [(f, k) for f, k in win if (f, k) not in taken]
            if len(win) < RUN_MIN:
                continue
            wc = [cams[f] for f, _ in win]
            wpx = np.array([cands[f][k][:2] for f, k in win])
            wts = tarr[[f for f, _ in win]]
            if not _shadow_says_air(wc, wpx, wts, size):
                continue
            flight = fit(wts, wpx, wc, size=size, screen=SCREEN_PX*scale)
            if judge(flight, size) is not None:
                continue
            found = _follow(flight, win, cands, usable, tarr, cams, seg, size, taken, scale)
            if found is None:
                continue
            flight, members = found
            if _contradicted(flight, members, whole, tarr, cams, cands, scale) or not _grounded(flight, members, tarr):
                continue
            anchors, free_rms = [], flight.rms
            if at_feet is not None:
                ends = [f for f in (min(members), max(members)) if at_feet(f, *cands[f][members[f]][:2])]
                if ends:
                    fs = sorted(members)
                    ground = np.array([f in ends for f in fs])
                    pin = fit(tarr[fs], np.array([cands[f][members[f]][:2] for f in fs]), [cams[f] for f in fs],
                              size=size, ground=ground, start=flight)
                    if pin is not None and pin.rms <= min(RMS_PX, free_rms+ANCHOR_SLACK_PX) and judge(pin, size) is None:
                        flight, anchors = pin, sorted(set(ends))
            taken.update(members.items())
            out.append({'flight': flight, 'members': members, 'anchors': anchors, 'free': free_rms})
    return out


def _contradicted(flight, members, run, tarr, cams, cands, scale=1.0):
    """Whether the run a flight was found in was seen off the flight while the flight says the ball was in the air."""
    launch, landing = flight.grounded(limit=4.0)
    lo = (flight.span[0]-1.0 if launch is None else launch)+CONTRA_S
    hi = (flight.span[1]+1.0 if landing is None else landing)-CONTRA_S
    if hi <= lo:
        return False
    off = [(f, k) for f, k in run if lo <= tarr[f] <= hi and members.get(f) != k and cams[f] is not None]
    if len(off) <= CONTRA_MIN:
        return False
    fs = [f for f, _ in off]
    q, front = pictures(flight, tarr[fs], [cams[f] for f in fs])
    d = np.hypot(*(q-np.array([cands[f][k][:2] for f, k in off])).T)
    against = int(np.sum(~front | ~np.isfinite(d) | (d > CONTRA_PX*scale)))
    frames = int(np.searchsorted(tarr, hi, 'right'))-int(np.searchsorted(tarr, lo))
    return against > max(CONTRA_MIN, CONTRA_SHARE*frames)


def _grounded(flight, members, tarr):
    """Whether a flight leaves and reaches the grass as a ball under gravity does, and is seen doing one of them."""
    launch, landing = flight.grounded(limit=4.0)
    if launch is None or landing is None:
        return False
    top = flight.top(launch, landing)[1]
    if landing-launch > AIRTIME_SLACK*2*math.sqrt(2*max(top, .1)/G)+.2:
        return False
    return tarr[min(members)]-launch <= GROUND_S or landing-tarr[max(members)] <= GROUND_S


def _follow(flight, win, cands, usable, tarr, cams, seg, size, taken, scale):
    """The flight followed to the peaks along its picture (up to ROUNDS rounds of taking the nearest peak of each frame
    within the member gate, GROW_S farther out each round, and fitting again): (flight, {frame: peak index}) or None
    when it stops being a flight."""
    members = {f: k for f, k in win}
    stretch = seg[win[0][0]]
    n = len(tarr)
    reach = [tarr[min(members)], tarr[max(members)]]    # how far out it has been followed: on across a hidden stretch
    for _ in range(ROUNDS):
        launch, landing = flight.grounded(limit=EXTEND_S)
        lo = flight.span[0]-EXTEND_S if launch is None else max(flight.span[0]-EXTEND_S, launch-.05)
        hi = flight.span[1]+EXTEND_S if landing is None else min(flight.span[1]+EXTEND_S, landing+.05)
        t0, t1 = tarr[min(members)], tarr[max(members)]
        reach = [max(lo, min(reach[0], t0)-GROW_S), min(hi, max(reach[1], t1)+GROW_S)]
        frames = [f for f in range(int(np.searchsorted(tarr, reach[0])), min(n, int(np.searchsorted(tarr, reach[1], 'right'))))
                  if seg[f] == stretch and cams[f] is not None and usable[f]]
        if not frames:
            if reach[0] <= lo and reach[1] >= hi:
                break
            continue
        q, front = pictures(flight, tarr[frames], [cams[f] for f in frames])
        gate0 = max(MEMBER_PX*scale, 3*(flight.rms or 0.0))
        got = {}
        for j, f in enumerate(frames):
            if not front[j]:
                continue
            gate = gate0+GROW_PX_S*scale*max(0.0, t0-tarr[f], tarr[f]-t1)
            best = None
            for k, (x, y, p) in enumerate(usable[f]):
                if p < 0 or (f, k) in taken:
                    continue
                d = math.hypot(x-q[j, 0], y-q[j, 1])
                if d <= gate and (best is None or d < best[0]):
                    best = (d, k)
            if best is not None:
                got[f] = best[1]
        if len(got) < RUN_MIN:
            return None
        if got == members:
            if reach[0] <= lo and reach[1] >= hi:
                break
            continue
        fs = sorted(got)
        again = fit(tarr[fs], np.array([cands[f][got[f]][:2] for f in fs]), [cams[f] for f in fs], size=size, start=flight)
        if judge(again, size) is not None:
            break
        flight, members = again, got
    return flight, members
